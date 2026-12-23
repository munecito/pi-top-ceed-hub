"""Start-up shutdown guard, with simulated hub frames (no hardware).
Run: python3 -I tests/test_hub_shutdown.py src/ceed_hub.py"""
import importlib.util, subprocess, sys, logging
spec = importlib.util.spec_from_file_location("ceed_hub", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
calls = []
m.subprocess.Popen = lambda args, **k: calls.append(args)
m.open_spi = lambda: None
m.load_brightness = lambda: None
def frame(shutdown, b=8, lid=1):
    v = (b << 3) | (lid << 2) | int(shutdown)
    return (m.parity(v) << 7) | v
def run(seq):
    calls.clear(); h = m.Hub()
    for x in seq: h.process(x)
    return bool(calls)
S, C, ID = frame(True), frame(False), 0b01111001
cases = [
 ("held from power-on: never shuts down", [S]*20, False),
 ("ID and bad frames don't arm it", [0x00, ID, S, S, S], False),
 ("held, released, then long press works", [S]*5 + [C] + [S, S], True),
 ("normal long press after start", [C, C, S, S], True),
 ("single request after arming is not enough", [C, S, C, S, C], False),
 ("bad parity frame ignored", [C, S ^ 0x80, S ^ 0x80], False),
]
bad = 0
for name, seq, want in cases:
    got = run(seq); ok = got == want; bad += not ok
    print("PASS" if ok else "FAIL", name)
sys.exit(bad)
