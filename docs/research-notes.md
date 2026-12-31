# Pi-TopCEED revival: research notes (2026-12-13)

## Hardware in scope
- pi-topCEED with hub v1 ("pthub", the same hub family as the original pi-top v1). The CEED has no battery.
- Raspberry Pi 3B now. Targets: Pi 4 and Pi 5.
- pi-topPROTO v1: a passive proto board with no electronics, so it needs no software.
- pi-topSPEAKER: the version is still to be confirmed (v1 = green PCB, v2 = black PCB).

## Key finding: pi-top still publishes the v1 hub driver code
- https://github.com/pi-top/pi-topd (Apache-2.0, v5.8.2, Nov 2026, built for **bookworm only**).
  - `pitopd/pthub/pthub_spi.py`: the hub v1 / CEED protocol.
  - `pitopd/pthub/pthub_i2c.py`: the pi-top v1 battery at I2C 0x0B. The CEED doesn't need it.
  - `pitopd/poweroff.py`: the legacy v1 poweroff sequence. Note the `cshigh` / "old kernel" quirk.
  - `pitopd/ptspeaker/ptspeaker.py`, `peripheral_manager.py`, `sys_config.py`: speaker setup.
- https://github.com/pi-top/pi-top-Python-SDK (Apache-2.0): has the device IDs and the CEED brightness range 0-10.
- packagecloud `pi-top/pi-top-os` has a `bookworm` suite and **no `trixie` suite**.
- Forum reports say pi-top's current install leaves old hubs non-functional, and staff have said, second-hand, that old hubs aren't a priority.

## Hub v1 SPI protocol (from pthub_spi.py)
- `/dev/spidev0.1` (SPI0, CE1), 9600 Hz, mode 0, 8 bits, MSB first. Single-byte full-duplex exchanges.
- Pi -> hub byte: `[7] brightness parity | [6:3] brightness 0-10 | [2] state parity | [1] screen off | [0] shutdown`.
  - Sending `0xFF` asks the hub for its state.
- Hub -> Pi byte: `[7] parity | [6:3] brightness | [2] lid open | [1] screen blanked | [0] shutdown requested`.
  - If bit 7 = 0 and bits 6:3 = 1111, the byte is a device ID instead: the low 3 bits are 000 for pi-top v1 and 001 for CEED.
- A shutdown request is accepted after 2 consecutive set bits. The Pi then sends its shutdown bit at poweroff so the hub cuts power.
- A community post (DesH) describes "0x20|level" for brightness. This conflicts with the above and needs verifying on the hardware.

## Speaker
- v1 speaker: I2C 0x71/0x72/0x73 (left/mono/right) enable register 0x00, plus a config write to 0x18. Audio comes **from the HDMI stream**.
  pi-topd forces **FKMS** and `hdmi_drive=2` for this setup. This is the biggest risk:
  - FKMS is deprecated.
  - The Pi 5 has no FKMS.
  - KMS ignores `hdmi_drive`, so it would likely need an EDID override that advertises audio.
- v2 speaker on the v1 hub: I2S through the HiFiBerry DAC overlay, under KMS. This is the more modern-friendly path.

## Community work
- https://github.com/DanC1985/Pi-Top-Pico-Hack: uses a Pico as a bridge to drive the hub (Pi 4).
- https://forum.pi-top.com/t/pi-top-1-with-raspberry-pi-5/2700: a CM5 on a v1 hub with brightness over SPI and the v2 speaker working.
  - Buttons appear as the input device "PT Global Button Controller".
- The old `python3-pt-hub-v1` deb (1.0.8) is reportedly in the archived zip linked in that thread.

## Pi 4 / Pi 5 notes
- spidev / smbus2 work on the Pi 5 (RP1).
- The video cable needs to change to micro-HDMI.
- Power budget through the hub needs checking, especially for the Pi 5.

## Hardware findings on the test CEED (2026-12-13)
- Pi 3B Rev 1.2, Trixie, kernel 6.18.65+rpt-rpi-v8, KMS (vc4-kms-v3d), labwc + PipeWire.
- I2C and SPI are enabled through raspi-config. The original config is saved as /boot/firmware/config.txt.orig-2026-12-13.
- **Hub responds on /dev/spidev0.1** (mode 0, 9600 Hz). Repeated 0xFF probes alternate between:
  - `0x79` = device-ID frame, id 001 = **CEED**
  - `0x44` = state frame: parity OK, brightness 8, lid open, not blanked, no shutdown
  - The first read after opening returned 0x00 (pi-topd ignores this during init).
  - This confirms the pi-topd protocol. The "0x20|level" community variant is not needed.
- **I2C bus 1: only 0x71 responds = pi-topSPEAKER v1, LEFT mode** (0x71=L, 0x72=R, 0x73=M).
  - 0x71 is a gate. Writing 0x01 to reg 0x00 allows writes to the codec at 0x18 ("W 30" in setup.cfg = 8-bit address 0x30).
  - The codec looks like a TI TLV320DAC31xx that receives I2S from the hub's HDMI audio extraction.
  - The register script is pi-topd `pitopd/ptspeaker/setup.cfg` (48 common W lines plus one L/R/M line each).
- **EDID** via the hub: BOE panel 1366x768, "NT14N41", EDID 1.3, 128 bytes, **no CEA extension**, so there is no audio.
  - vc4 reports `sad_count 0`, which means HDMI audio is disabled under KMS.
  - Plan: use `drm.edid_firmware=HDMI-A-1:edid/pitop-ceed.bin`, made of the same base block plus a CEA-861 extension with basic audio (2ch LPCM).
- Power: repeated "Undervoltage detected!" in the log, `get_throttled=0x50000` (undervoltage has occurred, throttling has occurred).
- mDNS (`<host>.local`) name resolution was unreliable right after reboots. Use the IP address for remote work.

## Progress 2026-12-13 (afternoon)
- Brightness write confirmed. Frames are built per pthub_spi `_parse_state_to_bits`. Sending 0x20 (level 4) then 0xC0 (level 8): the hub reports the new level about 0.5 s later. Hub replies alternate ID/state frames.
- EDID override: `edid/make_edid.py` adds a CTA-861 extension (underscan, basic audio, LPCM 2ch ADB, FL/FR SADB, HDMI VSDB).
  - Installed on the CEED to /usr/lib/firmware/edid/pitop-ceed.bin.
  - An initramfs hook (/etc/initramfs-tools/hooks/pitop-ceed-edid) is required because vc4.ko loads from the initramfs.
  - cmdline: `drm.edid_firmware=HDMI-A-1:edid/pitop-ceed.bin`. The original is saved as cmdline.txt.orig-2026-12-13.
  - Result: ELD sad_count=1, LPCM 2ch, and PipeWire now shows the "Built-in Audio Digital Stereo (HDMI)" sink.
- Speaker v1 init: `speaker/pt_speaker_v1_init.py` + `speaker/pt-speaker-v1.cfg` (vendor script) ran OK on gate 0x71 (L).
- A 440 Hz test tone was played to the HDMI sink. Awaiting a listening report from the user.

## ceed-hub service (first version, deployed to the CEED 2026-12-13)
- `ceed-hub/ceed_hub.py`: daemon + CLI + `poweroff-hub`. Socket /run/ceed-hub/ceed-hub.sock, group `video`.
- The daemon polls every 0.25 s. It applies queued brightness and blank changes, and powers off after 2 consecutive hub shutdown bits.
- `ceed-hub/systemd/`: ceed-hub.service, ceed-speaker.service (oneshot v1 speaker init), the system-shutdown hook (poweroff/halt only, after the filesystems are read-only), and the /usr/bin/ceed-hub wrapper.
- Installed on the CEED by hand to /usr/lib/ceed-hub, /etc/systemd/system, and /usr/lib/systemd/system-shutdown/ceed-hub-poweroff.
- Verified: device ID, status, brightness set/up, blank/unblank.
- Still to test: the power button triggering a clean shutdown, the hub cutting power, and the speaker after a cold boot.

## Power button and power-off (2026-12-13)
- Short press: the hub sends nothing. Long press (~3 s): the hub sets the shutdown bit (frame 0xC5 = brightness 8, lid open, shutdown), the daemon confirms 2 frames in a row, then `systemctl poweroff`, then the shutdown hook, then **the hub cuts power**. Fully working.
- Desktop-menu shutdown also leads to the hub cutting power (via the system-shutdown hook).
- After a cold power-up the hub may send only state frames (no ID frames) for a while, and the first byte after opening is 0x00.
- RPi OS ships /usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf. The CEED now has /etc/systemd/journald.conf.d/99-persistent.conf to keep logs.
- PSU: pi-top-branded 18 V 1 A, 5.5 mm barrel, centre positive. Undervoltage is still flagged on every boot (throttled=0x50000).

## Shutdown polish (2026-12-13, 0.2.1-0.2.2)
- Shutdown console text is hidden by blanking at daemon stop when `systemctl list-jobs` shows poweroff/halt.target. The unit has `After=display-manager.service`, so it stops before the desktop. Confirmed with the button and the menu.
- The hub resets to **brightness 5 after a power cut**: the log showed 10 before the power-off and 5 after the power-up. The level is now saved after it holds for 2 s and on stop, and restored on start.

## Clean-install test (2026-12-14, 8 GB card)
- Fresh Raspberry Pi OS Trixie 64-bit (reference image 2026-12-12, kernel 6.18.65+rpt-rpi-v8) on a Pi 3B Rev 1.2, then `apt update && apt upgrade`.
- `sudo apt install ./ceed-hub_0.2.3_all.deb` worked first time. The postinst ran `ceed-hub-setup`: SPI/I2C enabled, EDID written, cmdline.txt updated, initramfs rebuilt for both v8 and 2712 kernels, and both units enabled.
- The final apt "Download is performed unsandboxed as root ... couldn't be accessed by user '_apt'" notice is harmless. It appears whenever a local .deb sits in a home directory that `_apt` can't read.
- After a reboot, brightness and power management (button and power-off) worked as before. Sound was not tested on this install.

## Clean-install test (2026-12-17, 128 GB card)
- A fresh Trixie 64-bit image (Debian 13.8, kernel 6.18.65+rpt-rpi-v8) on the Pi 3B, then 0.2.3 installed from the .deb. Both services were active after a reboot. The speaker init found gate 0x71 (L). The EDID override gave an ELD with 2ch LPCM at 32/44.1/48 kHz, and the HDMI sink was the default.
- `speaker-test -c2 -t sine -f 440`: the tone was heard once only, on the **left channel**. This matches the speaker's L mode (gate 0x71), and the unit has a single speaker. Right-only audio is therefore silent on this setup.
- Possible improvement: a WirePlumber/PipeWire mono downmix. The speaker was an optional add-on (a CEED may have none, one or two), so this must be an **option**, not the default.
- The hostname set in Imager did not apply (the card reports Pi-CEED2026). This explains why `pi-ceed2026-128g.local` failed to resolve.

## Speaker mono mix (2026-12-17, 0.2.4)
- Codec P0 R63 (DAC data path) is 0x95 = left, 0xA5 = right, 0xB5 = mono mix (D5-D4 = 01/10/11). These are the L/R/M lines of pi-top's script.
- `SPEAKER_MIX=mono` makes the init use the M line on whatever gate is present. On gate 0x71 (L), a 440 Hz left tone and an 880 Hz right tone, 2 s apart, were **both heard**.
- Note: with `speaker-test -c2 -P 2` in mono, the left and right tones run together and sound like one tone. Use separate `-s 1` / `-s 2` runs with different pitches.
- Verified after installing the package and rebooting: the boot log says "initialised, mono mix" and `--status` shows "speaker mix: mono".

## Undervoltage diagnosis and hub board parts (2026-12-17/18)
Test: 60 s idle, 300 s of 4-core `stress-ng`, 60 s cool-down on the Pi 3B, sampled about once a second. Meter readings are relative to pi-topPROTO pin 6.

| Run | Supply | Undervoltage samples under load | Mean ARM clock under load | Pi USB-A 5 V under load (idle) |
|---|---|---|---|---|
| 12-17 14:05 | 18 V 1 A | 222/300 | 726 MHz | not measured (PROTO pin 2 stayed >= 5.04 V) |
| 12-17 14:14 | 18 V 1 A | 241/300 | 684 MHz | 4.73-4.86 V (4.95 V) |
| 12-17 14:46 | 18 V 1 A | 229/300 | 704 MHz | not measured (PROTO 3.3 V pin stayed >= 3.33 V) |
| 12-17 15:19 | 18 V 3.5 A | 183/300 | 796 MHz | 4.74-4.88 V (4.95 V) |
| 12-18 07:41, connectors reseated | 18 V 3.5 A | **0/300** | 1169 MHz | 4.86-4.89 V (4.98 V) |
| 12-18 08:45, connectors reseated | 18 V 1 A (stock) | **0/300** | 1164 MHz | 4.87-4.89 V (4.99 V) |

- The barrel input held 18.17-18.24 V on both supplies, and the hub's 5 V held at the PROTO header. **Neither the supply nor the hub's regulator was the cause.** The loss is between the hub and the Pi.
- Reseating the cable at the hub and the 40-pin connector at the Pi cleared the undervoltage. Contact resistance is the likely cause. The stock 1 A supply then passed the same test, so it is enough for this Pi 3B under full CPU load (no heavy USB load was tested).
- Measured at the USB port from + to -, the Pi had 4.98 V at idle, so the ground-side loss at idle was about 10 mV. It was not measured under load.
- Both runs after the reseat reached about 80 C near the end of the load phase, and then the Pi limited its clock because of heat (flags 0x20002), not voltage.
- Parts, read from the markings: U200 ATtiny24A (microcontroller, presumably the SPI hub controller); U4 STDP2600 (HDMI to DisplayPort, for the panel); U3 ST 25P20 (2 Mbit SPI flash, probably U4's firmware); U301 marked 54332, which matches the TI TPS54332 (28 V, 3.5 A buck converter, 0.8 V reference), with 33 uH inductor L300: the main 5 V regulator.
- Photos of the hub board ("pi-topCEED hub mk1"): [whole board](images/hub-mk1/whole-board.jpg), [power section](images/hub-mk1/power-section.jpg), [U200 ATtiny24A](images/hub-mk1/u200-attiny24a.jpg), [U301 54332](images/hub-mk1/u301-tps54332.jpg), [U4 STDP2600](images/hub-mk1/u4-stdp2600.jpg), [U3 25P20](images/hub-mk1/u3-25p20.jpg).
- The 5 V output is presumably set by a fixed resistor divider; there is no trim pot. 5.04 V is already correct, so there is no reason to change it.
- For a Pi 5: 3.5 A is the converter chip's maximum, and it is shared with the rest of the hub.

## Pi 5 power plan (2026-12-20, not yet tested)
Decision: try powering the Pi 5 from the hub through the 40-pin connector first, with the 18 V 3.5 A supply.
- Powering the Pi directly from the wall supply would bypass the hub's power-off, so it is not the first choice.
- The hub's USB-A port probably shares the 5 V regulator (not confirmed), so it is unlikely to offer more current. A forum user (DesH, pi-top v1 laptop) reports a Pi 5/CM5 running from that port with a short USB-C cable.
- The 18 V supply's 3.5 A rating is not the 5 V limit. The limit is the hub's TPS54332 (3.5 A, 17.5 W chip maximum; the board's inductor and cooling may allow less).
- Measured since (2026-12-30): the backlight takes about 1.9 W at the 18 V input; see "Pi 3B power baseline" below. The next item is the earlier estimate.
- Budget, **estimated, not measured**: display and backlight 3-5 W. If all of it runs from the 5 V rail, about 2.5-2.9 A is left for the Pi and everything else. If the backlight runs from 18 V, more is left. pi-top's chief engineer says the display runs from 18 V (see the forum reports below), which would leave most of the 3.5 A.
- Comparison: the user's other Pi 5 project (Pi 5 plus a Seeed mic array, servos and audio powered separately) runs from a 5 V 2 A supply over USB-C with no problems noticed.

Warnings on a Pi 5:
- "Not capable of supplying 5 A": likely on 40-pin power, because there is no USB PD negotiation. Harmless in itself. `PSU_MAX_CURRENT=3000` in the EEPROM config skips the negotiation and assumes a 3 A supply; the desktop message may need turning off separately. Avoid `PSU_MAX_CURRENT=5000` and `usb_max_current_enable=1`: they raise the USB limit from 600 mA to 1.6 A, which the hub may not be able to spare.
- Low voltage: a real sag. Fix the cause, don't hide it.

Step 1, with the Pi 3B: measure the backlight's power. **Done 2026-12-30**, see "Pi 3B power baseline" below.
- Put a meter (10 A DC range) in series with the 18 V input. Idea: a short adapter lead, 5.5 mm barrel socket to barrel plug, with the positive wire broken out for the meter. Keep centre positive. The hub's jack takes a 5.5 x 2.1 mm plug; the 18 V 3.5 A supply has a 5.5 x 2.5 mm plug and is used with an adapter.
- With the Pi idle, note the current at brightness 10, at brightness 1, and blanked (`ceed-hub blank` / `unblank`). Difference x 18 V = backlight power at the input.
- Connect and disconnect the meter only with the power off, and don't short the 18 V.

Step 2, with the Pi 5:
- Reseat the hub cable and the 40-pin connector. Use the 18 V 3.5 A supply and leave the Pi's USB-C port empty. **Never connect both power sources**; 40-pin power bypasses the Pi's USB-C input.
- Start with no USB devices. Log `vcgencmd pmic_read_adc EXT5V_V` and `vcgencmd get_throttled` at idle, then under gradually increasing CPU load.
- Stop if the voltage nears 4.75 V, an undervoltage flag appears, or the regulator or connectors get hot.
- If it passes, add the speaker and USB devices one at a time.
- Cooling is needed: the Pi 3B reached about 80 C in the load test.

Fallbacks: new crimped terminals and heavier wire for both 5 V and ground (the Pi 3B's loss was probably in the contacts), or a cap on the Pi 5's CPU clock.

Forum reports on a Pi 5 with the v1 hub (read 2026-12-20, not verified by us):
- https://forums.raspberrypi.com/viewtopic.php?t=363187 (January 2024): a user moved the 40-pin and HDMI cables from a Pi 3B+ to a loose Pi 5, on the stock 18 V 1 A supply. It booted "albeit with a power supply warning" and completed a build of 1 min 48 s "without any apparent thermal or power collapse". This suggests power through the 40-pin cable, but the post doesn't say so. No voltages, and the type of warning isn't given.
- https://forum.pi-top.com/t/2700: one user (Dani) says a Pi 5 did not work directly on the hub's GPIO, and runs the hub from a Pico instead. Another (DesH) reports brightness control over SPI working on a Pi 5/CM5.
- https://forum.pi-top.com/t/748 (April 2021): duwudi (forum title: pi-top Co-Founder & Chief Engineer) says the CEED's main display "is powered directly from the 18V power supply" and that "there is 3.5A available from the 5V DC-DC converter on the hub". If right, the display does not use up the 5 V budget above, and most of the 3.5 A is available to the Pi and accessories. Not confirmed on our board.
- Same thread: a Pirate Audio display on the pi-topPROTO made the CEED's backlight go to zero. It was blamed on power, but that board is understood to use SPI0 CE1 (GPIO 7) for its screen, the same chip select as the hub, so the hub probably took the screen data as commands. Don't fit accessories that use SPI0 CE1: stray bytes could also set the shutdown bit.
- https://forum.pi-top.com/t/1143 (January 2022): a Pi 4 on 32-bit Bullseye gave a distorted CEED picture until 1366x768 was set by hand. Check this in Pi 4 and Pi 5 tests.

## Pi 3B power baseline (recorded 2026-12-30)
Purpose: a baseline to judge whether the hub can power a Pi 5. Pi 3B, stock 18 V 1 A supply for every reading.
- 18 V and current: inline DC power meter at the hub's input. 5 V and 3.3 V: multimeter at pi-topPROTO pins 2 and 1, relative to pin 6. USB 5 V: a cut USB cable in a Pi USB port, relative to the port shell.
- `powerlog.sh` phases: 60 s idle, 300 s load, 60 s cool-down. Load 1 = a few seconds into the load; load 2 = peak current; load 3 = after heat throttling starts; cool 1 = a few seconds into cool-down; cool 2 = its end. Post-cooldown readings were taken a couple of minutes after powerlog exited.
- "-" = not measured. The 5 V, 3.3 V and USB readings come from different runs, not the same moment.

| Run | State | Input V | Input A | PROTO 5 V | PROTO 3.3 V | USB 5 V |
|---|---|---|---|---|---|---|
| After boot | shell | 18.283 | 0.200 | - | - | - |
| | brightness 1 | 18.295 | 0.157 | - | - | - |
| | blanked | 18.295 | 0.154 | - | - | - |
| | brightness 10 | 18.269 | 0.260 | - | - | - |
| 1, brightness 10 | idle | 18.268 | 0.270 | - | - | - |
| | load 1 | 18.269 (a) | 0.445 | - | - | - |
| | load 2 | - | 0.461 | - | - | - |
| | load 3 | - | 0.445 | - | - | - |
| | cool 1 | 18.266 | 0.275 | - | - | - |
| | cool 2 | 18.270 | 0.262 | - | - | - |
| 2, brightness 10 | idle | 18.268 | 0.270 | 5.06 | - | - |
| | load 1 | 18.225 | 0.444 | 5.04 | - | - |
| | load 2 | 18.222 | 0.457 | 5.04 | - | - |
| | load 3 | 18.225 | 0.444 | 5.04 | - | - |
| | cool 1 | 18.267 | 0.275 | 5.07 | - | - |
| | cool 2 | 18.267 | 0.265 | 5.07 | - | - |
| Post-cooldown | brightness 10 | 18.269 | 0.260 | 5.07 | - | - |
| | brightness 1 | 18.295 | 0.157 | 5.07 | - | - |
| Before run 3 | brightness 10 | 18.269 | 0.260 | - | 3.34 | - |
| 3, brightness 10 | idle | 18.267 | 0.268 | - | 3.34 | - |
| | load 1 | 18.228 | 0.435 | - | 3.34 | - |
| | load 2 | 18.222 | 0.460 | - | 3.34 | - |
| | load 3 | 18.227 | 0.437 | - | 3.34 | - |
| | cool 1 | 18.266 | 0.277 | - | 3.34 | - |
| | cool 2 | 18.267 | 0.263 | - | 3.34 | - |
| Post-cooldown | brightness 10 | 18.270 | 0.260 | - | 3.34 | - |
| | brightness 1 | 18.296 | 0.157 | - | 3.34 | - |
| | brightness 6 | 18.285 | 0.201 | 5.07 | 3.34 | - |
| Before run 4 | brightness 10 | 18.267 | 0.259 | - | - | 4.98 |
| 4, brightness 10 | idle | 18.265 | 0.268 | - | - | 4.98 |
| | load 1 | 18.225 | 0.430 | - | - | 4.87 |
| | load 2 | 18.222 | 0.459 | - | - | 4.84 |
| | load 3 (b) | - | - | - | - | - |
| | cool 1 | 18.265 | 0.272 | - | - | 4.97 |
| | cool 2 | 18.268 | 0.263 | - | - | 4.98 |
| Post-cooldown | brightness 10 | 18.268 | 0.261 | - | - | 4.98 |
| | brightness 1 | 18.295 | 0.158 | - | - | 4.98 |
| | brightness 6 | 18.283 | 0.202 | - | - | 4.98 |
| Hub powered down | after shutdown | 18.333 | 0.001 | - | - | - |

(a) Probably a leftover idle reading; the other runs show about 18.225 V. (b) Missed. The raw data had USB 4.97 V here, which doesn't fit a loaded Pi, so it is left out.

- The current spiked briefly to 0.350 A during boot. The meter can miss very short spikes. Under load, the current rose slowly with temperature until throttling began.

Findings:
- Input power with the Pi idle: 2.8 W blanked, 2.9 W at brightness 1, 3.7 W at 6, 4.75 W at 10. Peak with full CPU load at brightness 10: 8.4 W. **The backlight takes about 1.9 W at brightness 10.**
- The PROTO 5 V read 5.07 V at both brightness 1 and 10. This hints that the backlight runs from 18 V, but the expected change on 5 V is only 10-20 mV, so it is not proof.
- CPU load adds about 3.5 W at the input, or about 0.6 A at 5 V (assuming 88% converter efficiency, not measured). On the same assumption the 5 V regulator's peak load is about 1.1 A, or 1.5 A if the backlight is on 5 V too, against the chip's 3.5 A maximum.
- From idle to peak load, the PROTO 5 V fell 0.03 V but the USB 5 V fell 0.14 V. That implies about 0.18 ohm between the two points, including the ground side and the Pi 3B's own board.

What this suggests for a Pi 5 (**estimates, not yet proven**):
- A Pi 5 at full CPU load with no extra USB devices needs roughly 1.6-2 A at 5 V, about 0.6-0.75 A at the 18 V input with the display on. The hub's regulator should manage it, though its cooling at that current is untested. The 3.5 A supply gives more margin than the stock 1 A one.
- The hub-to-Pi wiring is the likely limit. Extrapolating the USB readings gives about 4.75 V at 1.5 A and 4.64 V at 2.0 A, close to where undervoltage warnings start. This is rough: the multimeter steps are 10 mV and a Pi 5's board will differ. Holding 4.75 V at 2.5 A needs about half the present path resistance.
- Working expectation: a Pi 5 with no additional USB peripherals will be fine on the existing power setup. Step 2 above is the test. If the voltage is too low, use the fallbacks above.

## Sound after a cold start (2026-12-23)
Background: M0YGH reported that CEED sound sometimes failed after the first power-on of the day, and came back after reseating the HDMI plug. Their OS version was not stated.
- Test: the CEED (Pi 3B, ceed-hub 0.2.4, single v1 speaker on gate 0x71, mono mix on) was unplugged for over 24 hours, then powered on with the HDMI cable undisturbed. Checks were made over SSH before anything was touched.
- At boot: the speaker set-up ran at 20.5 s ("initialised, mono mix"); ceed-hub started at 27.7 s, the hub sent ID frames, and brightness was restored to 8. No undervoltage (throttled=0x0).
- The ELD showed 1 SAD (LPCM, 2 channels, 32/44.1/48 kHz), and the default PipeWire sink was "Built-in Audio Digital Stereo (HDMI)".
- `speaker-test -c 2 -t sine -f 440 -l 1` was heard as one continuous tone of about 10 s (left and right, about 5 s each, both on the one speaker because of mono mix). **Pass.**
- One cold start on one unit, so an intermittent fault can't be ruled out. The fixed EDID override means the Pi doesn't depend on what the panel reports at boot, which may be why it works. Waiting for M0YGH's results on their units.

## Start-up shutdown request (2026-12-23, 0.2.5)
- munecito (pi-top [1] laptop, Pi 4) saw one "hub shutdown request (1/2)" during start-up after switching on with the power button.
- Reproduced on the CEED: switched on with a 4 s press. The daemon started at 27.8 s, and the hub's first state frame had the shutdown bit set. The next frame had it clear. So **the hub remembers a long press that switched it on and reports it once**, about 28 s later, long after the button was released.
- Pre-0.2.5 code needed two requests in a row, so it survived this, but only because the hub reports it once.
- 0.2.5: the daemon ignores shutdown requests until it has seen a frame with the bit clear ("power button ready"). Verified on the CEED: the request was logged as ignored, the button became ready on the next frame, and a 3 s long press afterwards still shut down, with the hub cutting power. Offline test: tests/test_hub_shutdown.py.

## 0.2.6 on the CEED (2026-12-23)
- Built on the CEED (both packages; `dh-dkms` and `device-tree-compiler` are now build dependencies). Only `ceed-hub` was installed: the CEED has no battery.
- Speaker detection (PR #2) before install, read-only: 0x71 answered, 0x43 did not, so `detect_speaker()` returned v1. After install, config.txt was unchanged (no hifiberry-dac line) and /etc/default/ceed-hub kept only SPEAKER_MIX=mono.
- After install: both services active, the v1 speaker re-initialised with mono mix, HDMI still the default sink. Brightness 1 and back to 8 seen on screen; the test tone heard.
- Not tested by us: a v2 speaker on a CEED, ceed-hub-battery on a laptop (munecito tested it on a Pi 4), anything on a Pi 5.

## Battery: real discharge test, and the driver in the kernel (2026-12-24)
- Reported by munecito in https://github.com/raspberrypi/linux/pull/7902, on the pi-top laptop with that PR's trial kernel (6.18.70-v8+, `rpi-update pulls/7902`) and the kernel's own `sbs-battery` module.
- Unplugged at about 12:32 at about 96%, mostly idle. Warnings at 15% (16:22) and 10% (16:34); at 5% (16:44) the last warning came and the laptop shut itself down, after about 4 h 15 min. With the charger back it started normally, with no filesystem errors in the boot messages. One run on one laptop, so the shutdown stays experimental.
- The PR (`CONFIG_BATTERY_SBS=m` in all five Raspberry Pi defconfigs) was merged into `rpi-6.18.y` the same day. Not yet known: which packaged kernel will first include it.
- `BUILD_EXCLUSIVE_CONFIG="!CONFIG_BATTERY_SBS"` in the DKMS config skips kernels that have the driver. Checked with DKMS 3.2.2 and dummy kernel configs (driver set: skipped; not set: goes on to build), not yet on a Pi. To check: `dkms status` shows no build for that kernel, and `modinfo -n sbs-battery` points to `kernel/drivers/power/supply/`.

## 0.2.7 on the CEED (2026-12-30)
- Built on the CEED; all three test files passed. Only `ceed-hub` was installed, over 0.2.6: the CEED has no battery. Compared with 0.2.6, its only functional change is the v2 speaker's WirePlumber setting.
- After a reboot: both services active, no bad hub frames, brightness restored, v1 speaker initialised with the mono mix kept, HDMI still the default sink, `throttled=0x0`.
- Tested by hand: brightness from the keyboard and the Screen Brightness app, the power button (shutdown and power-up), and music through the v1 speaker.
- DKMS rule (PR #6), run with DKMS 3.2.2 on the Pi 5 dev machine against the real 6.18.65 `rpi-v8` headers: the driver builds as they are, and with `CONFIG_BATTERY_SBS=m` added to a copy it is skipped (exit 77, which the package's install script accepts). A full install on a kernel that includes the driver is not tested yet.
- Not tested by us: ceed-hub-battery 0.2.7 on a laptop, and the v2 speaker.
