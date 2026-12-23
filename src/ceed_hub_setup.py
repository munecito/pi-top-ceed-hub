#!/usr/bin/env python3
"""ceed-hub-setup: configure Raspberry Pi OS for the pi-top v1 hub (pi-topCEED).

  ceed-hub-setup [--enable]   enable SPI/I2C and install the HDMI-audio EDID override
  ceed-hub-setup --remove     remove the EDID override and the pi-topSPEAKER v2
                              overlay (SPI/I2C are left enabled)
  ceed-hub-setup --status     show what is configured
  ceed-hub-setup --speaker-mix mono|auto
                              mono: each pi-topSPEAKER v1 plays both channels mixed
                              auto: each plays the channel it is set to (default)
  ceed-hub-setup --speaker auto|v2|v1
                              auto: enable the pi-topSPEAKER v2 (I2S) if it is
                              found (default; --enable does this too)
                              v2: enable it without looking for it
                              v1: turn it off, and don't look for it again
  ceed-hub-setup --battery on|off
                              pi-top laptop battery (run by the ceed-hub-battery package)

Why the EDID override: the hub passes on the panel's EDID, which has no CTA-861
extension, so the KMS driver (vc4) treats the panel as a DVI sink and sends no
HDMI audio. The pi-topSPEAKER v1 gets its audio from the hub's HDMI audio
extraction, so it stays silent. The override is the panel's own base block plus
a CTA-861 extension that declares basic 2-channel LPCM audio. It is loaded with
drm.edid_firmware=<connector>:edid/ceed-hub.bin.

All steps are idempotent. A reboot is needed after changes, except for
--speaker-mix, which re-initialises the speaker straight away.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import time

BOOT = "/boot/firmware"
CONFIG_TXT = BOOT + "/config.txt"
CMDLINE_TXT = BOOT + "/cmdline.txt"
FW_NAME = "edid/ceed-hub.bin"
FW_PATH = "/usr/lib/firmware/" + FW_NAME
STATE_DIR = "/var/lib/ceed-hub"
SAVED_EDID = STATE_DIR + "/panel-edid.bin"
PARAM = "drm.edid_firmware"
DEFAULTS = "/etc/default/ceed-hub"
SPEAKER_UNIT = "ceed-hub-speaker.service"
SPEAKER_V2 = ("hifiberry-dac", "pi-topSPEAKER v2")  # (overlay, label in config.txt)
I2C_BUS = 1
SPEAKER_V1_ADDRS = (0x71, 0x72, 0x73)
SPEAKER_V2_ADDR = 0x43  # from pi-top's SDK, pitop/common/common_ids.py
BATTERY = ("pi-top-battery", "pi-top laptop battery")
BATTERY_DTBO = "/usr/lib/ceed-hub/pi-top-battery.dtbo"
OVERLAY_DIR = BOOT + "/overlays"

changed = []  # needs a reboot
saved = []    # takes effect without one


def say(msg):
    print("ceed-hub-setup: " + msg)


# ---------------------------------------------------------------- EDID

def build_audio_edid(original):
    """The panel's base block plus a CTA-861 extension with basic audio."""
    base = bytearray(original[:128])
    if base[:8] != bytes.fromhex("00ffffffffffff00"):
        raise ValueError("not an EDID")
    base[126] = 1
    base[127] = (-sum(base[:127])) & 0xFF
    blocks = bytes([
        0x23, 0x09, 0x07, 0x07,              # Audio: LPCM 2ch, 32/44.1/48 kHz, 16/20/24 bit
        0x83, 0x01, 0x00, 0x00,              # Speaker allocation: FL/FR
        0x65, 0x03, 0x0C, 0x00, 0x10, 0x00,  # HDMI VSDB (OUI 00-0C-03), phys addr 1.0.0.0
    ])
    ext = bytearray(128)
    ext[0:4] = bytes([0x02, 0x03, 4 + len(blocks), 0xC0])  # CTA v3, underscan + basic audio
    ext[4:4 + len(blocks)] = blocks
    ext[127] = (-sum(ext[:127])) & 0xFF
    return bytes(base + ext)


def is_our_override(edid):
    """True if edid is a base block followed by exactly our audio extension."""
    if len(edid) != 256 or edid[126] != 1:
        return False
    return build_audio_edid(edid[:128])[128:] == edid[128:]


def connected_hdmi():
    """[(connector name, path)] for connected HDMI connectors."""
    found = []
    for path in sorted(glob.glob("/sys/class/drm/card*-HDMI-A-*")):
        try:
            with open(path + "/status") as f:
                if f.read().strip() == "connected":
                    found.append((path.split("-", 1)[1], path))
        except OSError:
            pass
    return found


def read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def write(path, data, mode="w"):
    tmp = path + ".ceed-hub.tmp"
    with open(tmp, mode) as f:
        f.write(data)
    os.replace(tmp, path)


def install_edid():
    """Returns the connector name the override was installed for, or None."""
    conns = connected_hdmi()
    if not conns:
        say("no connected HDMI display found: skipping the EDID override")
        return None
    name, path = conns[0]
    live = read(path + "/edid", "rb")
    if len(live) < 128:
        say("%s gives no EDID: skipping the EDID override" % name)
        return None

    if is_our_override(live):
        # An override is already active, so recover the panel's base block from it.
        original = bytearray(live[:128])
        original[126] = 0
        original[127] = (-sum(original[:127])) & 0xFF
        original = bytes(original)
    elif live[126] != 0:
        say("%s already has extension blocks (an HDMI monitor?): no override needed" % name)
        return None
    else:
        original = live[:128]
        os.makedirs(STATE_DIR, exist_ok=True)
        if not os.path.exists(SAVED_EDID) or read(SAVED_EDID, "rb") != original:
            write(SAVED_EDID, original, "wb")

    new = build_audio_edid(original)
    if not os.path.exists(FW_PATH) or read(FW_PATH, "rb") != new:
        os.makedirs(os.path.dirname(FW_PATH), exist_ok=True)
        write(FW_PATH, new, "wb")
        changed.append("EDID override written to " + FW_PATH)
    return name


# ---------------------------------------------------------------- boot files

def set_cmdline_param(connector):
    line = read(CMDLINE_TXT).strip()
    args = [a for a in line.split() if not a.startswith(PARAM + "=")]
    if connector:
        args.append("%s=%s:%s" % (PARAM, connector, FW_NAME))
    new = " ".join(args)
    if new != line:
        if not os.path.exists(CMDLINE_TXT + ".ceed-hub.bak"):
            shutil.copy2(CMDLINE_TXT, CMDLINE_TXT + ".ceed-hub.bak")
        write(CMDLINE_TXT, new + "\n")
        changed.append("cmdline.txt updated")


def enable_interfaces():
    text = read(CONFIG_TXT)
    wanted = ("dtparam=i2c_arm=on", "dtparam=spi=on")
    missing = [w for w in wanted if not re.search(r"^\s*" + re.escape(w) + r"\s*$", text, re.M)]
    if not missing:
        return
    if shutil.which("raspi-config"):
        subprocess.run(["raspi-config", "nonint", "do_i2c", "0"], check=False)
        subprocess.run(["raspi-config", "nonint", "do_spi", "0"], check=False)
    text = read(CONFIG_TXT)
    still = [w for w in wanted if not re.search(r"^\s*" + re.escape(w) + r"\s*$", text, re.M)]
    if still:
        if not os.path.exists(CONFIG_TXT + ".ceed-hub.bak"):
            shutil.copy2(CONFIG_TXT, CONFIG_TXT + ".ceed-hub.bak")
        write(CONFIG_TXT, text.rstrip("\n") + "\n\n[all]\n# ceed-hub\n" + "\n".join(still) + "\n")
    changed.append("I2C and SPI enabled in config.txt")


def has_overlay(text, overlay):
    return bool(re.search(r"^[ \t]*dtoverlay=" + re.escape(overlay) + r"[ \t]*(,.*)?$", text, re.M))


def set_overlay(overlay, label, on):
    """Add or remove a dtoverlay line. Only lines added here are ever removed."""
    text = read(CONFIG_TXT)
    ours = "# ceed-hub: %s\ndtoverlay=%s\n" % (label, overlay)
    if on:
        if has_overlay(text, overlay):
            return
        new = text.rstrip("\n") + "\n\n[all]\n" + ours
    else:
        block = "\n[all]\n" + ours
        # Keep [all] if other lines follow it: they may depend on it.
        new = text[:-len(block)] if text.endswith(block) else text.replace(ours, "")
        if has_overlay(new, overlay):
            say("config.txt has a dtoverlay=%s line that ceed-hub did not add: remove it by hand" % overlay)
        if new == text:
            return
    if not os.path.exists(CONFIG_TXT + ".ceed-hub.bak"):
        shutil.copy2(CONFIG_TXT, CONFIG_TXT + ".ceed-hub.bak")
    write(CONFIG_TXT, new)
    changed.append("%s %s in config.txt" % (label, "enabled" if on else "disabled"))


def set_battery(on):
    target = "%s/%s.dtbo" % (OVERLAY_DIR, BATTERY[0])
    if on:
        if not os.path.exists(BATTERY_DTBO):
            sys.exit("ceed-hub-setup: the ceed-hub-battery package is not installed")
        new = read(BATTERY_DTBO, "rb")
        if not os.path.exists(target) or read(target, "rb") != new:
            write(target, new, "wb")
            changed.append("battery overlay written to " + target)
        set_overlay(*BATTERY, on=True)
    else:
        set_overlay(*BATTERY, on=False)
        if os.path.exists(target) and not has_overlay(read(CONFIG_TXT), BATTERY[0]):
            os.remove(target)
            changed.append("battery overlay removed")


def update_initramfs():
    if shutil.which("update-initramfs"):
        say("updating initramfs")
        subprocess.run(["update-initramfs", "-u", "-k", "all"], check=False,
                       stdout=subprocess.DEVNULL)


# ---------------------------------------------------------------- options

def get_option(name):
    m = re.search(r"^\s*" + name + r"=\"?(\w+)", read(DEFAULTS), re.M) if os.path.exists(DEFAULTS) else None
    return m.group(1).lower() if m else "auto"


def set_option(name, value):
    """Save an option in DEFAULTS. "auto" is the default, so it is not written."""
    lines = read(DEFAULTS).splitlines() if os.path.exists(DEFAULTS) else [
        "# ceed-hub options (see ceed-hub-setup --help)"]
    lines = [l for l in lines if not re.match(r"\s*" + name + "=", l)]
    if value != "auto":
        lines.append("%s=%s" % (name, value))
    if any(l.strip() and not l.lstrip().startswith("#") for l in lines):
        write(DEFAULTS, "\n".join(lines) + "\n")
    elif os.path.exists(DEFAULTS):
        os.remove(DEFAULTS)


# ---------------------------------------------------------------- speaker version

def detect_speaker():
    """Return "v1", "v2" or None. Only reads from the I2C bus.

    0x43 is a common address, so a v1 speaker wins over it. A device that a
    kernel driver already uses can't be read here, so it is never taken for one.
    """
    device = "/dev/i2c-%d" % I2C_BUS
    for _ in range(10):  # it may have been enabled a moment ago
        if os.path.exists(device):
            break
        time.sleep(0.2)
    try:
        from smbus2 import SMBus
        with SMBus(I2C_BUS) as bus:
            def answers(addr):
                for _ in range(3):
                    try:
                        bus.read_byte(addr)
                        return True
                    except OSError:
                        time.sleep(0.05)
                return False
            if any(answers(a) for a in SPEAKER_V1_ADDRS):
                return "v1"
            return "v2" if answers(SPEAKER_V2_ADDR) else None
    except (ImportError, OSError) as e:
        say("could not look for a speaker: %s" % e)
        return None


def apply_speaker():
    """Apply the saved choice. Not finding a v2 speaker never turns it off."""
    choice = get_option("SPEAKER")
    if choice != "auto":
        set_overlay(*SPEAKER_V2, on=choice == "v2")
    elif not has_overlay(read(CONFIG_TXT), SPEAKER_V2[0]) and detect_speaker() == "v2":
        say("pi-topSPEAKER v2 found at I2C 0x%02x. If that is another device, run: "
            "sudo ceed-hub-setup --speaker v1" % SPEAKER_V2_ADDR)
        set_overlay(*SPEAKER_V2, on=True)


def set_speaker(choice):
    if get_option("SPEAKER") != choice:
        set_option("SPEAKER", choice)
        saved.append("speaker choice set to " + choice)
    apply_speaker()


# ---------------------------------------------------------------- speaker mix

def set_speaker_mix(mix):
    if mix not in ("mono", "auto"):
        sys.exit("ceed-hub-setup: --speaker-mix takes mono or auto")
    if get_option("SPEAKER_MIX") != mix:
        set_option("SPEAKER_MIX", mix)
        changed.append("speaker mix set to " + mix)
    # Re-run the speaker init now (the same codec script as at boot).
    r = subprocess.run(["systemctl", "restart", SPEAKER_UNIT], check=False)
    if r.returncode == 0:
        say("speaker init re-run (%s)" % mix)


# ---------------------------------------------------------------- actions

def enable():
    enable_interfaces()
    connector = install_edid()
    if connector:
        set_cmdline_param(connector)
    if any("EDID" in c or "cmdline" in c for c in changed):
        update_initramfs()
    apply_speaker()


def remove():
    if os.path.exists(FW_PATH):
        os.remove(FW_PATH)
        changed.append("EDID override removed")
    if PARAM in read(CMDLINE_TXT):
        set_cmdline_param(None)
    if changed:
        update_initramfs()
    set_overlay(*SPEAKER_V2, on=False)


def status():
    cmd = read(CMDLINE_TXT)
    cfg = read(CONFIG_TXT)
    print("SPI enabled:      %s" % bool(re.search(r"^\s*dtparam=spi=on", cfg, re.M)))
    print("I2C enabled:      %s" % bool(re.search(r"^\s*dtparam=i2c_arm=on", cfg, re.M)))
    print("EDID override:    %s" % (FW_PATH if os.path.exists(FW_PATH) else "not installed"))
    m = re.search(PARAM + r"=(\S+)", cmd)
    print("kernel parameter: %s" % (m.group(1) if m else "not set"))
    print("speaker mix:      %s" % get_option("SPEAKER_MIX"))
    print("speaker v2:       %s (choice: %s)" % (has_overlay(cfg, SPEAKER_V2[0]), get_option("SPEAKER")))
    print("battery:          %s" % has_overlay(cfg, BATTERY[0]))
    for name, path in connected_hdmi():
        live = read(path + "/edid", "rb")
        print("%s EDID:     %d bytes, %s" % (name, len(live),
              "audio override active" if is_our_override(live) else "display's own"))


def main(argv):
    action = argv[0] if argv else "--enable"
    if action in ("-h", "--help"):
        print(__doc__)
        return
    if action == "--status":
        status()
        return
    if os.geteuid() != 0:
        sys.exit("ceed-hub-setup: must be run as root")
    if not os.path.exists(CMDLINE_TXT):
        sys.exit("ceed-hub-setup: %s not found (is this Raspberry Pi OS?)" % CMDLINE_TXT)
    if action == "--speaker-mix":
        set_speaker_mix(argv[1].lower() if len(argv) > 1 else "")
        for c in changed:
            say(c)
        return
    if action == "--enable":
        enable()
    elif action == "--speaker":
        if argv[1:] not in (["auto"], ["v1"], ["v2"]):
            sys.exit("ceed-hub-setup: --speaker takes auto, v1 or v2")
        set_speaker(argv[1])
    elif action == "--battery":
        if argv[1:] not in (["on"], ["off"]):
            sys.exit("ceed-hub-setup: --battery takes on or off")
        set_battery(argv[1] == "on")
    elif action == "--remove":
        remove()
    else:
        sys.exit("ceed-hub-setup: unknown option " + action)
    for c in saved + changed:
        say(c)
    if changed:
        say("reboot to apply the changes")
    elif not saved:
        say("nothing to change")


if __name__ == "__main__":
    main(sys.argv[1:])
