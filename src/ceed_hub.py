#!/usr/bin/env python3
"""ceed-hub: driver for the pi-top v1 hub (pi-topCEED / original pi-top) on
modern Raspberry Pi OS.

The hub talks over SPI0 CE1 (/dev/spidev0.1), at 9600 Hz in mode 0, using
single-byte full-duplex frames. The protocol comes from pi-top/pi-topd
(pitopd/pthub/pthub_spi.py and pitopd/poweroff.py, Apache-2.0).

Pi -> hub frame:  [7] brightness parity  [6:3] brightness 0-10
                  [2] parity of bits 1:0 [1] screen off  [0] shutdown
                  0xFF = "send me your state"
Hub -> Pi frame:  [7] parity of bits 6:0 [6:3] brightness
                  [2] lid open           [1] screen blanked  [0] shutdown request
                  0b01111xxx = device-ID frame (xxx: 000 pi-top v1, 001 CEED)

Commands:
  ceed-hub daemon                 run the service (owns the SPI device)
  ceed-hub status                 show the hub's state
  ceed-hub brightness [N|up|down] get or set the backlight (0-10)
  ceed-hub blank | unblank        turn the backlight off or on
  ceed-hub poweroff-hub           final step of a power-off: ask the hub to cut power
"""
import json
import logging
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time

SPI_BUS, SPI_CS, SPI_HZ = 0, 1, 9600
CYCLE = 0.25  # seconds between frames, as in pi-topd
SOCK_DIR = "/run/ceed-hub"
SOCK_PATH = SOCK_DIR + "/ceed-hub.sock"
SOCK_GROUP = "video"
SHUTDOWN_CONFIRMATIONS = 2  # consecutive shutdown bits, as in pi-topd
DEVICE_NAMES = {0b000: "pi-top v1", 0b001: "pi-topCEED"}

log = logging.getLogger("ceed-hub")


def parity(value):
    return bin(value).count("1") & 1


def encode(brightness, screen_off=False, shutdown=False):
    """Build a Pi -> hub state frame."""
    if not 0 <= brightness <= 10:
        raise ValueError("brightness must be 0-10")
    state = (int(screen_off) << 1) | int(shutdown)
    return (parity(brightness) << 7) | (brightness << 3) | (parity(state) << 2) | state


def decode(byte):
    """Decode a hub -> Pi frame. Returns a dict, or None if the parity is wrong."""
    if byte >> 3 == 0b01111:
        return {"type": "id", "id": byte & 0b111}
    if parity(byte & 0x7F) != byte >> 7:
        return None
    return {
        "type": "state",
        "brightness": (byte >> 3) & 0xF,
        "lid_open": bool(byte & 0b100),
        "blanked": bool(byte & 0b010),
        "shutdown": bool(byte & 0b001),
    }


def open_spi():
    from spidev import SpiDev

    spi = SpiDev()
    spi.open(SPI_BUS, SPI_CS)
    spi.max_speed_hz = SPI_HZ
    spi.mode = 0
    spi.bits_per_word = 8
    return spi


class Hub:
    def __init__(self):
        self.spi = open_spi()
        self.lock = threading.Lock()
        self.pending = None  # (brightness, screen_off) to send
        self.state = {"device": None, "brightness": None, "lid_open": None,
                      "blanked": None, "shutdown_requests": 0, "bad_frames": 0}
        self._shutdown_count = 0
        self._shutdown_started = False

    def xfer(self, byte):
        return self.spi.xfer2([byte], SPI_HZ)[0]

    def process(self, byte):
        if byte != getattr(self, "_last_byte", None):
            log.debug("hub byte %s %s", hex(byte), format(byte, "08b"))
            self._last_byte = byte
        frame = decode(byte)
        st = self.state
        if frame is None or byte == 0x00:
            st["bad_frames"] += 1
            return
        if frame["type"] == "id":
            name = DEVICE_NAMES.get(frame["id"], "unknown (%d)" % frame["id"])
            if st["device"] != name:
                log.info("hub identifies as %s", name)
                st["device"] = name
            return
        # A blanked screen reports brightness 0. Keep the last real level.
        if not (frame["blanked"] and frame["brightness"] == 0):
            if st["brightness"] != frame["brightness"]:
                log.info("brightness %s", frame["brightness"])
            st["brightness"] = frame["brightness"]
        for key in ("lid_open", "blanked"):
            if st[key] != frame[key]:
                log.info("%s %s", key, frame[key])
            st[key] = frame[key]
        self._handle_shutdown(frame["shutdown"])

    def _handle_shutdown(self, requested):
        if not requested:
            self._shutdown_count = 0
            return
        self._shutdown_count += 1
        self.state["shutdown_requests"] += 1
        log.info("hub shutdown request (%d/%d)", self._shutdown_count, SHUTDOWN_CONFIRMATIONS)
        if self._shutdown_count >= SHUTDOWN_CONFIRMATIONS and not self._shutdown_started:
            self._shutdown_started = True
            log.warning("power button pressed: powering off")
            subprocess.Popen(["systemctl", "poweroff"])

    def request(self, brightness=None, screen_off=None):
        with self.lock:
            cur_b, cur_off = self.pending or (self.state["brightness"], self.state["blanked"])
            b = cur_b if brightness is None else brightness
            off = cur_off if screen_off is None else screen_off
            if b is None:
                b = 8
            self.pending = (max(0, min(10, b)), bool(off))

    def run(self, stop):
        while not stop.is_set():
            with self.lock:
                pending, self.pending = self.pending, None
            if pending is not None:
                frame = encode(pending[0], screen_off=pending[1])
                log.debug("send %s (brightness %d, off %s)", hex(frame), *pending)
                self.process(self.xfer(frame))
            else:
                self.process(self.xfer(0xFF))
            stop.wait(CYCLE)
        self.spi.close()


def serve(hub, stop):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                words = self.rfile.readline().decode().split()
                reply = command(hub, words)
            except Exception as exc:  # report to the client; keep serving
                reply = {"error": str(exc)}
            self.wfile.write((json.dumps(reply) + "\n").encode())

    os.makedirs(SOCK_DIR, exist_ok=True)
    if os.path.exists(SOCK_PATH):
        os.unlink(SOCK_PATH)
    server = socketserver.ThreadingUnixStreamServer(SOCK_PATH, Handler)
    try:
        import grp
        os.chown(SOCK_PATH, 0, grp.getgrnam(SOCK_GROUP).gr_gid)
        os.chmod(SOCK_PATH, 0o660)
    except (KeyError, PermissionError) as exc:
        log.warning("socket permissions not set: %s", exc)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stop.wait()
    server.shutdown()


def command(hub, words):
    if not words or words[0] == "status":
        return dict(hub.state)
    cmd, arg = words[0], (words[1] if len(words) > 1 else None)
    if cmd == "brightness":
        if arg is None:
            return {"brightness": hub.state["brightness"]}
        cur = hub.state["brightness"] or 0
        level = cur + 1 if arg == "up" else cur - 1 if arg == "down" else int(arg)
        hub.request(brightness=max(0, min(10, level)), screen_off=False)
        return {"brightness": max(0, min(10, level))}
    if cmd == "blank":
        hub.request(screen_off=True)
        return {"blanked": True}
    if cmd == "unblank":
        hub.request(screen_off=False)
        return {"blanked": False}
    raise ValueError("unknown command: " + cmd)


def daemon(debug=False):
    import signal

    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO, format="%(message)s")
    dev = "/dev/spidev%d.%d" % (SPI_BUS, SPI_CS)
    for _ in range(60):  # udev may still be creating the device at boot
        if os.path.exists(dev):
            break
        time.sleep(0.5)
    else:
        log.error("%s not found: is SPI enabled? (sudo ceed-hub-setup, then reboot)", dev)
        sys.exit(0)
    hub = Hub()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    threading.Thread(target=serve, args=(hub, stop), daemon=True).start()
    log.info("ceed-hub running on /dev/spidev%d.%d", SPI_BUS, SPI_CS)
    hub.run(stop)


def client(words):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3)
        try:
            s.connect(SOCK_PATH)
        except (FileNotFoundError, ConnectionRefusedError):
            sys.exit("ceed-hub: service not running (systemctl status ceed-hub)")
        except PermissionError:
            sys.exit("ceed-hub: permission denied (add the user to the '%s' group)" % SOCK_GROUP)
        s.sendall((" ".join(words) + "\n").encode())
        reply = json.loads(s.makefile().readline())
    if "error" in reply:
        sys.exit("ceed-hub: " + reply["error"])
    for key, value in reply.items():
        print("%s: %s" % (key, value))


def poweroff_hub():
    """Ask the hub to cut power, as pi-topd's legacy pt-poweroff does.

    This runs from a systemd-shutdown hook, after the filesystems have been
    remounted read-only. It reads the current brightness so the screen comes
    back at the same level next time (clamped to 3-10, as pi-topd does).
    """
    spi = open_spi()
    state = None
    for _ in range(6):
        frame = decode(spi.xfer2([0xFF], SPI_HZ)[0])
        if frame and frame["type"] == "state":
            state = frame
            break
        time.sleep(CYCLE)
    brightness = state["brightness"] if state and not state["blanked"] else 8
    brightness = max(3, min(10, brightness))
    reply = spi.xfer2([encode(brightness, screen_off=True, shutdown=True)], SPI_HZ)[0]
    spi.close()
    print("ceed-hub: asked hub to power off (brightness %d, reply %s)" % (brightness, hex(reply)))


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.split("Commands:")[1].strip("\n"))
        return
    if argv[0] == "daemon":
        daemon(debug="--debug" in argv[1:])
    elif argv[0] == "poweroff-hub":
        poweroff_hub()
    else:
        client(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
