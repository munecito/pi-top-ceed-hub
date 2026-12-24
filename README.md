# ceed-hub

Community support for the **pi-top v1 hub**, as used in the **pi-topCEED** and the original **pi-top [1] laptop**, on current
**Raspberry Pi OS (Debian 13 "Trixie", 64-bit)**.

pi-top's own software (`pi-topd`) no longer supports the v1 hub on new OS releases.
This package brings the hardware back to full function with a small, self-contained driver.

![A pi-topCEED with its lower cover open, showing the hub mk1, pi-topPROTO, pi-topSPEAKER v1 and a Raspberry Pi 3B. The screen shows the Control Centre reporting Debian 13 (trixie), arm64.](docs/images/pi-topCEED-trixie.jpg)

*The test unit: hub mk1, pi-topPROTO, pi-topSPEAKER v1 and a Raspberry Pi 3B, running Raspberry Pi OS Trixie 64-bit with ceed-hub.*

> **This repository was built by Claude**, Anthropic's AI assistant. For help, questions or changes,
> read [Credits and getting help](#credits-and-getting-help) first. It explains how to give Claude this
> repository as context, so you get answers from the full project background.

## What works

| Feature | Status |
|---|---|
| Screen brightness (0–10) and blanking | ✅ `ceed-hub brightness 6`, `ceed-hub blank` / `unblank` |
| Keyboard brightness keys (any keyboard, including Bluetooth) | ✅ handled by the service, so they work on the desktop, the console and the login screen |
| Original pi-top laptop's own brightness keys | ✅ they send F20/F21, which a udev rule translates |
| **Screen Brightness** app (Preferences menu) | ✅ |
| Keyboard volume / mute keys and the taskbar volume control | ✅ Raspberry Pi OS's own controls, which work once the speaker's output (HDMI for v1, I2S for v2) is the default |
| Power button (hold ~3 s) → clean shutdown | ✅ |
| Hub cuts power at the end of a shutdown | ✅ |
| pi-topSPEAKER v1 (green PCB) through HDMI audio | ✅ set up automatically at boot |
| pi-topPROTO | ✅ passive board, needs no software |
| pi-topSPEAKER v2 (black PCB, I2S) | ✅ found and set up at install (tested on a Raspberry Pi 4) |
| Original pi-top laptop lid: screen off when closed | ✅ done by the hub itself |
| pi-topPULSE | ❌ not yet |
| Original pi-top v1 laptop battery | ✅ with the extra `ceed-hub-battery` package (the CEED has no battery); low-battery shutdown is experimental |

Tested on a Raspberry Pi 3B in a pi-topCEED, including clean installs on fresh Raspberry Pi OS images, and on an original
pi-top [1] laptop with a Raspberry Pi 4 (8 GB) and a pi-topSPEAKER v2.
Work on Raspberry Pi 5 support starts in early 2027. **Pi 4 owners with a pi-topCEED:** we'd like your help testing then.
Watch this repository, or open an issue to say you can test.

**Speakers:** the pi-topSPEAKER v1 was an optional add-on, so a CEED may have none, one or two. A single speaker
in left (L) or right (R) mode plays only that channel of stereo audio. With one speaker, run
`sudo ceed-hub-setup --speaker-mix mono` so that it plays both channels (see [Use](#use)).
The original pi-top laptop below has the newer pi-topSPEAKER v2 instead. It is found and set up at install (see
[pi-topSPEAKER v2](#pi-topspeaker-v2)), and `--speaker-mix` does not apply to it.

## The original pi-top laptop

Tested on this pi-top [1] by [munecito](https://github.com/munecito).

![pi-top [1] laptop running Raspberry Pi OS Trixie](docs/photos/laptop-open.jpg)

| Part | Details |
|---|---|
| Laptop | Original pi-top [1] with the pi-top v1 hub |
| Computer | Raspberry Pi 4 Model B Rev 1.5, 8 GB |
| Screen | 1920x1080, panel LC133LF2L01 |
| Keyboard | Built in (USB ID 258a:6a88) |
| Speaker | pi-topSPEAKER v2 |
| Battery | Pi-Top Battery v2.1 (CEED LTD), Li-ion, 14.8 V, 2900 mAh (42.9 Wh); held 95 % of that in December 2026 |
| Charger | Original pi-top adapter YHY-18003000: 18 V, 3 A, centre positive, 5.5 x 2.1 mm plug |
| Storage | 32 GB microSD card |
| System | Raspberry Pi OS Trixie (Debian 13), 64-bit |

| Battery icon | Inside: hub, v2 speaker and Pi 4 |
|---|---|
| ![Battery icon on the desktop](docs/photos/battery-icon.jpg) | ![The hub, speaker and Raspberry Pi 4 inside the laptop](docs/photos/inside.jpg) |

![The keyboard and trackpad](docs/photos/keyboard.jpg)

## Install

Download `ceed-hub_<version>_all.deb` from the [Releases](https://github.com/uChip/pi-top-ceed-hub/releases) page, then:

```sh
sudo apt install ./ceed-hub_<version>_all.deb
sudo reboot
```

The installer runs `ceed-hub-setup`, which:

1. enables SPI and I2C in `/boot/firmware/config.txt`
2. builds an **EDID override** from the attached panel and adds
   `drm.edid_firmware=HDMI-A-1:edid/ceed-hub.bin` to `/boot/firmware/cmdline.txt`
3. rebuilds the initramfs, so that the override is available when the display driver loads
4. looks for a pi-topSPEAKER v2 and, if it finds one, enables it (see [pi-topSPEAKER v2](#pi-topspeaker-v2))

Check the configuration with `sudo ceed-hub-setup --status`. `apt remove ceed-hub` removes the EDID override
and the speaker v2 overlay, and leaves SPI and I2C enabled.

### Original pi-top laptop: battery

The laptop also needs the `ceed-hub-battery` package. It gives you the normal desktop battery icon, warnings
at 15% and 10%, and a shutdown at 5% (experimental):

```sh
sudo apt install ./ceed-hub_<version>_all.deb ./ceed-hub-battery_<version>_all.deb
sudo reboot
```

It builds the kernel's own `sbs-battery` driver with DKMS, because Raspberry Pi OS kernels have not included it. This needs
kernel 6.18 or newer. Raspberry Pi
[merged a change](https://github.com/raspberrypi/linux/pull/7902) on 24 December 2026 that adds the driver to their 6.18
kernel, but it still has to reach a kernel update. DKMS skips kernels that already include the driver. The rest of this package is still needed.

- **The low-battery shutdown is experimental.** It has worked in one full discharge on one laptop: warnings at 15% and 10%, then
  a shutdown at 5%, after about 4 hours 15 minutes of mostly idle use. Save your work when you see the warnings.
- **UPower is the backstop.** With its default settings it powers off at 2%, below this package's 5%. The package depends on
  UPower and starts it together with the low-battery service, so you don't need to set it up. The power-off at 2% is not tested.
- **The driver writes to the battery.** To read the charge in mAh or mWh, it switches the units in the battery's BatteryMode
  register and then puts them back. The desktop's battery icon causes this all the time: we counted 35 writes in 25 seconds.
  This is standard Smart Battery behaviour, but pi-top's own software only ever read the battery. Reading the percentage, as the
  low-battery check does, writes nothing.

## Use

```sh
ceed-hub status                 # device, brightness, lid, blank state
ceed-hub brightness 7           # or: up / down
ceed-hub blank                  # backlight off; ceed-hub unblank to restore
```

Users must be in the `video` group to send commands. The default Raspberry Pi OS user already is.

### Speaker channels

Each pi-topSPEAKER v1 plays the channel it is set to: left, right or mono. If your CEED has only one speaker set to
left or right, you will miss half of any stereo sound. Make every speaker play a mono mix of both channels with:

```sh
sudo ceed-hub-setup --speaker-mix mono   # takes effect at once and is kept across reboots
sudo ceed-hub-setup --speaker-mix auto   # back to the default: each speaker plays its own channel
```

The setting is stored in `/etc/default/ceed-hub`. It uses the speaker's own mono-mix mode, so it works everywhere,
including the console and the login screen.

### pi-topSPEAKER v2

The v2 speaker uses I2S instead of HDMI audio. The installer looks for it at I2C address 0x43. If it is there, the installer adds
`dtoverlay=hifiberry-dac` to config.txt, and after a reboot the speaker is the default sound output.

The speaker pops when its sound card switches on or off. ceed-hub keeps the card on after the first sound, so it does not
pop between sounds. This uses a little more power.

Other boards can use the same address. If the installer gets it wrong, or you add the speaker later, choose yourself and reboot:

```sh
sudo ceed-hub-setup --speaker auto       # look for the speaker again (the default)
sudo ceed-hub-setup --speaker v2         # enable it without looking
sudo ceed-hub-setup --speaker v1         # turn it off, and keep it off after updates
```

## How it works

- **Hub protocol:** single-byte full-duplex frames on SPI0 CE1 (`/dev/spidev0.1`), at 9600 Hz in mode 0. The format is
  documented at the top of `src/ceed_hub.py`. It comes from pi-top's
  [pi-topd](https://github.com/pi-top/pi-topd) (Apache-2.0).
- **Power-off:** a `systemd-shutdown` hook (`ceed-hub-poweroff`) sends the shutdown frame after the
  filesystems are read-only. It does nothing on reboot.
- **Speaker audio:** the pi-topSPEAKER v1 plays audio that the hub extracts from the HDMI signal. The
  CEED panel's EDID has no audio block, so under KMS the Pi sends no HDMI audio.
  The EDID override adds a CTA-861 block that declares 2-channel LPCM audio. The speaker's codec is then
  configured over I2C, using pi-top's register script. HDMI is made the preferred PipeWire output.
  The pi-topSPEAKER v2 takes I2S from the Pi's GPIO pins (`hifiberry-dac` overlay), and ranks above HDMI when enabled.
- **Laptop brightness keys:** the laptop's keyboard sends F20 and F21, and a udev hwdb rule turns them into the standard keys.
- **Laptop battery:** a standard Smart Battery on I2C (0x0B), read by the kernel's `sbs-battery` driver through a small
  overlay. A service warns at 15% and 10%, and shuts down at 5%.

## Build

```sh
sudo apt install debhelper dh-dkms device-tree-compiler
dpkg-buildpackage -us -uc -b
```

This builds both packages. The logic tests need no hardware:

```sh
python3 tests/test_hub_shutdown.py src/ceed_hub.py
python3 tests/test_speaker_setup.py src/ceed_hub_setup.py
python3 tests/test_battery_guard.py src/battery_guard.py
```

## Notes

- **Power supply:** the stock pi-topCEED supply is 18 V, 1 A, with a 5.5 mm centre-positive plug. If Raspberry Pi OS
  reports undervoltage, first power off, unplug, and reseat the cable between the hub and the Pi at both ends. On the test unit
  (Pi 3B) that cleared the warnings, while a higher-current 18 V supply alone did not.
  The stock supply then ran a 5-minute full CPU load without undervoltage.
- **Laptop charger:** the original pi-top [1] laptop's charger is different: 18 V, 3 A, 5.5 x 2.1 mm, centre positive (pi-top model
  YHY-18003000).
- `docs/research-notes.md` has the full reverse-engineering and test log.

## Credits and getting help

This project was researched, written and tested by **Claude**, Anthropic's AI assistant, working through
Claude Code with the repository owner ([uChip](https://github.com/uChip)), who supplied the hardware and the
hands-on testing. The original pi-top laptop support was added with
[munecito](https://github.com/munecito), also using Claude, and tested on their laptop. It builds on pi-top's open-source [pi-topd](https://github.com/pi-top/pi-topd).

**Asking Claude about this project.** Claude doesn't remember past conversations or watch this repository. Give it
the repository as context, and it can answer questions or make changes with the full background:

- **Claude Code** (recommended). Clone the repository and start Claude in it. Claude Code reads
  [`CLAUDE.md`](CLAUDE.md) automatically, which points it to the protocol details and the research notes.
  ```sh
  git clone https://github.com/uChip/pi-top-ceed-hub.git
  cd pi-top-ceed-hub
  claude
  ```
  Then ask, for example: *"Add support for the pi-topPULSE"* or *"Why is my speaker silent?"*
  If Claude Code runs on a different computer from the pi-top, it can work on the pi-top over SSH.
- **claude.ai.** Upload or paste `CLAUDE.md`, `docs/research-notes.md` and the relevant source file, and ask your question.

Bug reports and pull requests are welcome through GitHub issues.

## Contributors

- [uChip](https://github.com/uChip): the project, tested on a pi-topCEED. The code was written with Claude (Anthropic).
- [munecito](https://github.com/munecito): original pi-top laptop support (brightness keys, pi-topSPEAKER v2 and the battery),
  testing on a pi-top [1] with a Raspberry Pi 4, and the laptop photos.

## License

Apache-2.0, except `battery/sbs-battery.c`, which comes from the Linux kernel (GPL-2.0-or-later). Parts are derived from pi-top's pi-topd. See `debian/copyright`.
This is not an official pi-top product.
