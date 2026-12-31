# CLAUDE.md: context for Claude (and other AI assistants) working on ceed-hub

This file is loaded automatically by Claude Code when it runs in this repository.
It gives an assistant the context needed to answer questions or make changes. Human contributors
may find it useful too.

## What this project is
ceed-hub is a Debian package that restores the **pi-top v1 hub**, as used in the **pi-topCEED** (and the original
pi-top v1 laptop), on **Raspberry Pi OS Trixie, 64-bit**. pi-top's `pi-topd` dropped support for the v1 hub
on newer OS releases. This package is a small, independent replacement for the v1-hub parts of it.
Claude (Anthropic) wrote it in December 2026, working with the repository owner on real hardware: a pi-topCEED with a
Raspberry Pi 3B, a pi-topSPEAKER v1 and a pi-topPROTO.

## Layout
- `src/ceed_hub.py`: the hub daemon (`ceed-hub daemon`), the CLI client, and `poweroff-hub`. The protocol is documented in its docstring.
- `src/ceed_hub_brightness.py`: the GTK "Screen Brightness" app (desktop entry in `data/`).
- `src/ceed_hub_setup.py`: `ceed-hub-setup`. Enables SPI/I2C, builds and installs the EDID override, and edits cmdline.txt and the initramfs.
- `src/pt_speaker_v1_init.py`: pi-topSPEAKER v1 codec init. It replays `data/pt-speaker-v1.cfg` (pi-top's register script).
- `src/battery_guard.py`: low-battery warnings and shutdown (package `ceed-hub-battery`). Its logic test is `tests/test_battery_guard.py`.
- `battery/`: the kernel's `sbs-battery` driver (GPL, unmodified) and the overlay for the pi-top laptop battery, both for `ceed-hub-battery`.
- `data/`: shell wrappers, the systemd-shutdown hook, the initramfs hook, and the WirePlumber rules that prefer HDMI, or the pi-topSPEAKER v2 when it is enabled.
- `debian/`: debhelper packaging. The systemd units are `debian/ceed-hub.service` and `debian/ceed-hub.ceed-hub-speaker.service`.
- `docs/research-notes.md`: the full reverse-engineering and test log. **Read this first** for hardware facts.
- `docs/samples/`: the test unit's panel EDID, original and with the audio extension added.

## Hardware facts (verified on hardware)
- Hub v1: `/dev/spidev0.1`, 9600 Hz, mode 0, single-byte full-duplex frames. Pi→hub: `[7] parity(brightness) [6:3] brightness 0-10 [2] parity(bits1:0) [1] screen off [0] shutdown`. `0xFF` = poll.
  Hub→Pi: `[7] parity [6:3] brightness [2] lid open [1] blanked [0] shutdown request`. `0b01111xxx` is an ID frame (001 = CEED, 000 = pi-top v1).
  After a cold power-up the hub may send no ID frames. The first byte after opening can be 0x00.
  After a power cut the hub always starts at brightness 5, so the daemon saves the level to /var/lib/ceed-hub/brightness and restores it.
  The daemon blanks the screen when it is stopped during a poweroff or halt (not a reboot), to hide the shutdown console text.
- Power button: only a long press (~3 s) sets the shutdown bit. Sending a frame with the shutdown bit set makes the hub cut power,
  so this is done only from the systemd-shutdown hook, after the filesystems are read-only.
  The daemon ignores shutdown requests until it has seen a frame with the bit clear (0.2.5): the hub remembers a long press
  that switched it on and reports it in its first frame, about 28 s later. Test: `python3 -I tests/test_hub_shutdown.py src/ceed_hub.py`.
- Original pi-top laptop keyboard: USB 258a:6a88. Its brightness keys send F20 (scan code 0x7006f, down) and F21 (0x70070, up).
  `data/61-ceed-hub-keyboard.hwdb` translates them to the standard brightness keys.
- pi-topSPEAKER v1: an I2C gate at 0x71/0x72/0x73 (L/R/M) on register 0x00, and a TI codec at 0x18. Audio comes from the hub's
  extraction of the HDMI audio stream. The CEED panel EDID (BOE NT14N41, 1366x768) has no CTA extension, so KMS sends no
  audio. That is why the EDID override exists.
  The codec's channel select (P0 R63) is 0x95 L, 0xA5 R, 0xB5 mono mix. `ceed-hub-setup --speaker-mix mono` (0.2.4) uses the
  script's M line on any gate. It is opt-in, because a CEED may have no speaker, one, or two.
- pi-topSPEAKER v2: I2S through `dtoverlay=hifiberry-dac`, with no I2C set-up. Tested on a v1 hub in the original pi-top laptop with a Pi 4.
  It answers at I2C 0x43 (pi-top's SDK uses the same address), so `ceed-hub-setup` enables it when a read there works and no v1
  speaker is found. 0x43 is a common address and the overlay uses the I2S GPIO pins, so `--speaker v1|v2` overrides this and is
  remembered in `/etc/default/ceed-hub`. The logic test is `tests/test_speaker_setup.py`.
  It pops when its card switches on or off. `52-ceed-hub-speaker-v2.conf` keeps the card on after the first sound.
- pi-top v1 laptop battery: a standard Smart Battery (SBS) at I2C 0x0B. It sometimes misses a request (error -121), so the
  driver needs `sbs,i2c-retry-count`. With 10 retries, 60 of 60 full reads worked.
  pi-topd only read the battery. `sbs-battery` also writes: energy and charge reads switch the units bit (15) of BatteryMode
  (0x03) and restore it. Traced on the test laptop: 35 writes in 25 s from `wf-panel-pi`, 12 for one read of `uevent`, all to 0x03. Capacity (%) and status reads, all that `battery_guard.py` uses, don't write. Don't change the overlay's
  `compatible` to a TI part or add `sbs,disable-charger-broadcasts`: both add more writes.
- UPower was not installed on the Trixie test laptop, and the panel's battery icon reads `/sys/class/power_supply` directly.
  `ceed-hub-battery` depends on it, and its service starts it (`Wants=upower.service`), even when `upower.service` is disabled.
  It reads this battery well and its critical action is PowerOff (sleep isn't available) at 2%, a backstop below the guard's
  5%. That power-off itself has not been tested.
- The stock PSU is 18 V 1 A, 5.5 mm, centre positive. Undervoltage on the test Pi 3B came from the hub-to-Pi
  connectors, not the supply: reseating them cleared it (see research notes). The hub's 5 V regulator is a TPS54332 (3.5 A max).
  Measured with the Pi 3B at brightness 10: 4.75 W idle and 8.4 W peak at the 18 V input, of which the backlight is about 1.9 W.
  For a Pi 5 the likely limit is the hub-to-Pi wiring, not the regulator (estimate; see "Pi 3B power baseline" in the notes).

## Not yet done (good first tasks)
- pi-topPULSE.
- The low-battery shutdown is experimental: besides the simulated battery, it has had one real
  discharge test, on one laptop (2026-12-24, see research notes).
- Raspberry Pi 4 and Pi 5 testing: micro-HDMI cabling, power budget, connector naming (HDMI-A-1 vs HDMI-A-2).
- An ID-frame handshake at cold start, and optional labwc shortcuts for keyboards without brightness keys.
- Note: volume keys are handled by Raspberry Pi OS (labwc → `wfpanelctl volumepulse`). Changing the volume while muted unmutes first; this is volumepulse behaviour, not a bug.

## Rules for changes
- **Never risk the hardware.** It is old and irreplaceable. Don't write unknown SPI frames or I2C registers. Never send the
  shutdown bit outside the power-off path. Don't drive GPIO pins the hub uses.
- Keep runtime dependencies to Debian packages (`python3-spidev`, `python3-smbus2`). Don't use pip.
- `ceed-hub-setup` must stay idempotent and reversible (`--remove`).
- Credit pi-topd (Apache-2.0) for anything derived from it.
- Build with `dpkg-buildpackage -us -uc -b`. Test on real hardware before release when possible.
