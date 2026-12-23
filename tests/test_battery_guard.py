"""Run anywhere on Linux: python3 tests/test_battery_guard.py src/battery_guard.py"""
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("guard", sys.argv[1])
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("guard", loader)); loader.exec_module(m)
D, C = "Discharging", "Charging"
cases = {
    "full, on battery": ([(D, 80)] * 5, []),
    "warns once at 15 and once at 10": ([(D, 16), (D, 15), (D, 14), (D, 10), (D, 9)], ["warn", "warn"]),
    "starts already at 8: one warning": ([(D, 8), (D, 8)], ["warn"]),
    "shuts down after 3 low readings": ([(D, 5)] * 3, ["last-warning", "shutdown"]),
    "charger plugged in cancels": ([(D, 5), (D, 5), (C, 5), (D, 5), (D, 5)], ["last-warning", "last-warning"]),
    "failed reads never shut down": ([(None, None)] * 10, []),
    "failed read resets the count": ([(D, 5), (D, 5), (None, None), (D, 5)], ["last-warning", "last-warning"]),
    "nonsense value ignored": ([(D, 65535)] * 5, []),
    "charging while low is fine": ([(C, 2)] * 5, []),
    "warns again after charging": ([(D, 15), (C, 20), (D, 15)], ["warn", "warn"]),
}
bad = 0
for name, (steps, want) in cases.items():
    g = m.Guard(); got = [a for a in (g.step(*s) for s in steps) if a]
    ok = got == want; bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"got {got}, want {want}")
print(f"{len(cases) - bad} of {len(cases)} passed"); sys.exit(bool(bad))
