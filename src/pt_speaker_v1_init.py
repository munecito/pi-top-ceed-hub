#!/usr/bin/env python3
"""Initialise a pi-topSPEAKER v1 (green PCB) on a pi-top v1 hub / pi-topCEED.

Behaviour mirrors pi-top/pi-topd ptspeaker.py (Apache-2.0): open the write
gate at 0x71/0x72/0x73 (L/R/M), replay the codec register script to the codec
at 7-bit address 0x18, then close the gate.
Usage: pt_speaker_v1_init.py [config_file] [l|r|m|auto]

SPEAKER_MIX=mono in the environment (set in /etc/default/ceed-hub by
`ceed-hub-setup --speaker-mix mono`) makes every speaker play a mono mix of
both channels. It uses the script's own "M" lines (codec P0 R63 = 0xB5, as
pi-top writes for a speaker switched to M), whichever gate the speaker is on.
The default, SPEAKER_MIX=auto, plays the channel the speaker is set to."""
import os
import sys
import time

from smbus2 import SMBus

BUS = 1
GATE_REG = 0x00
CODEC_ADDR = 0x18
GATES = {"l": 0x71, "r": 0x72, "m": 0x73}


def present(bus, addr):
    try:
        bus.read_byte(addr)
        return True
    except OSError:
        return False


def main():
    here = os.path.dirname(os.path.realpath(__file__))
    cfg = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "pt-speaker-v1.cfg")
    mode = sys.argv[2] if len(sys.argv) > 2 else "auto"
    mix = os.environ.get("SPEAKER_MIX", "auto").strip().lower()
    if mix not in ("auto", "mono"):
        print("unknown SPEAKER_MIX %r, using auto" % mix, file=sys.stderr)
        mix = "auto"
    for _ in range(60):  # udev may still be creating the device at boot
        if os.path.exists("/dev/i2c-%d" % BUS):
            break
        time.sleep(0.5)
    else:
        sys.exit("/dev/i2c-%d not found: is I2C enabled?" % BUS)
    with SMBus(BUS) as bus:
        modes = [m for m, a in GATES.items() if present(bus, a)] if mode == "auto" else [mode]
        if not modes:
            sys.exit("no pi-topSPEAKER v1 found at 0x71-0x73")
        for m in modes:
            gate = GATES[m]
            key = "m" if mix == "mono" else m
            bus.write_byte_data(gate, GATE_REG, 0x01)
            try:
                with open(cfg) as f:
                    for line in f:
                        parts = line.split()
                        if not parts or parts[0].lower() not in ("w", key):
                            continue
                        reg, values = int(parts[2], 16), [int(v, 16) for v in parts[3:]]
                        bus.write_i2c_block_data(CODEC_ADDR, reg, values)
            finally:
                bus.write_byte_data(gate, GATE_REG, 0x00)
            print(f"pi-topSPEAKER v1 ({m}, gate 0x{gate:02x}) initialised"
                  + (", mono mix" if key != m else ""))


if __name__ == "__main__":
    main()
