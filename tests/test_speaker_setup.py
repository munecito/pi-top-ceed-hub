"""Run anywhere: python3 tests/test_speaker_setup.py src/ceed_hub_setup.py"""
import importlib.util, os, sys, tempfile, types
spec = importlib.util.spec_from_file_location("setup", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.time.sleep = lambda s: None
m.say = lambda msg: None
BASE = "dtparam=i2c_arm=on\ndtparam=spi=on\n"
OURS = "\n[all]\n# ceed-hub: pi-topSPEAKER v2\ndtoverlay=hifiberry-dac\n"
devices, misses = set(), {}


class SMBus:
    def __init__(self, bus): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def read_byte(self, addr):
        misses[addr] = misses.get(addr, 0) - 1
        if addr not in devices or misses[addr] >= 0:
            raise OSError(121, "Remote I/O error")
        return 0
    def __getattr__(self, name): raise AssertionError("not a plain read: " + name)


sys.modules["smbus2"] = types.SimpleNamespace(SMBus=SMBus)
A, V1, V2 = (lambda: m.set_speaker("auto")), (lambda: m.set_speaker("v1")), (lambda: m.set_speaker("v2"))
UP = m.apply_speaker  # what an install or update runs
cases = {  # name: (devices, reads missed first, config.txt before, steps, enabled after, saved choice)
    "v2 found at install": ({0x43}, {}, BASE, [UP], True, "auto"),
    "v2 found on the third read": ({0x43}, {0x43: 2}, BASE, [UP], True, "auto"),
    "no speaker": (set(), {}, BASE, [UP], False, "auto"),
    "v1 speaker wins over 0x43": ({0x43, 0x72}, {}, BASE, [UP], False, "auto"),
    "manual v1 is kept by an update": ({0x43}, {}, BASE, [UP, V1, UP], False, "v1"),
    "manual v2 without detection": (set(), {}, BASE, [V2, UP], True, "v2"),
    "back to auto": ({0x43}, {}, BASE, [V1, A], True, "auto"),
    "not found never turns it off": (set(), {}, BASE + OURS, [UP, A], True, "auto"),
    "the user's own line is kept": (set(), {}, BASE + "dtoverlay=hifiberry-dac\n", [V1], True, "v1"),
}
bad = 0
for name, (found, missed, before, steps, want_on, want_choice) in cases.items():
    with tempfile.TemporaryDirectory() as d:
        m.CONFIG_TXT, m.DEFAULTS = os.path.join(d, "config.txt"), os.path.join(d, "ceed-hub")
        m.write(m.CONFIG_TXT, before); m.write(m.DEFAULTS, "SPEAKER_MIX=mono\n")
        devices.clear(); devices.update(found); misses.clear(); misses.update(missed)
        for step in steps: step()
        text = m.read(m.CONFIG_TXT)
        got = (m.has_overlay(text, "hifiberry-dac"), m.get_option("SPEAKER"), m.get_option("SPEAKER_MIX"))
        ok = got == (want_on, want_choice, "mono") and text.count("dtoverlay=") <= 1 and text.startswith(BASE)
        bad += not ok
        print("PASS" if ok else "FAIL", name, "" if ok else f"got {got}, config.txt: {text!r}")
print(f"{len(cases) - bad} of {len(cases)} passed"); sys.exit(bool(bad))
