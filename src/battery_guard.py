#!/usr/bin/env python3
"""Warn when the pi-top battery is low, and shut down safely before it is empty.

Reads the kernel's battery (sbs-battery). A failed read never counts as low.
Options for testing: --dry-run (never shuts down), --dir PATH, --interval S.
"""
import argparse
import glob
import os
import pwd
import subprocess
import sys
import time

WARN_AT = (15, 10)   # percent: one warning at each level
SHUTDOWN_AT = 5      # percent
CONFIRMATIONS = 3    # low readings in a row before shutting down


class Guard:
    """Decides what to do from each reading. Has no side effects."""

    def __init__(self):
        self.warned = set()
        self.low = 0

    def step(self, status, capacity):
        if status is None or capacity is None or not 0 <= capacity <= 100:
            self.low = 0
            return None
        if status != "Discharging":
            self.warned.clear()
            self.low = 0
            return None
        if capacity <= SHUTDOWN_AT:
            self.low += 1
            if self.low >= CONFIRMATIONS:
                return "shutdown"
            return "last-warning" if self.low == 1 else None
        self.low = 0
        due = [w for w in WARN_AT if capacity <= w and w not in self.warned]
        self.warned.update(due)
        return "warn" if due else None


def read_battery(directory):
    try:
        for path in sorted(glob.glob(directory + "/*")):
            with open(path + "/type") as f:
                if f.read().strip() != "Battery":
                    continue
            with open(path + "/status") as f:
                status = f.read().strip()
            with open(path + "/capacity") as f:
                return status, int(f.read())
    except (OSError, ValueError):
        pass
    return None, None


def notify(title, text):
    """Show a message on every logged-in desktop."""
    for bus in glob.glob("/run/user/*/bus"):
        uid = int(bus.split("/")[3])
        if uid < 1000:
            continue
        try:
            user = pwd.getpwuid(uid).pw_name
            subprocess.run(
                ["runuser", "-u", user, "--", "env", "DBUS_SESSION_BUS_ADDRESS=unix:path=" + bus,
                 "gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
                 "--object-path", "/org/freedesktop/Notifications",
                 "--method", "org.freedesktop.Notifications.Notify",
                 "pi-top battery", "0", "battery-caution", title, text, "[]", "{'urgency': <byte 2>}", "0"],
                timeout=5, check=False, stdout=subprocess.DEVNULL)
        except (KeyError, OSError, subprocess.SubprocessError) as exc:
            print("cannot show message:", exc, flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--dir", default="/sys/class/power_supply")
    p.add_argument("--interval", type=float, default=20)
    p.add_argument("--test-message", action="store_true")
    a = p.parse_args()
    if a.test_message:
        notify("Battery test", "This is only a test of the low-battery message.")
        return
    guard = Guard()
    while True:
        status, capacity = read_battery(a.dir)
        action = guard.step(status, capacity)
        if action:
            print(f"{action}: {status} {capacity}%", flush=True)
        if action == "warn" and not a.dry_run:
            notify("Battery low", f"{capacity}% left. Please plug in the charger.")
        elif action == "last-warning" and not a.dry_run:
            notify("Battery almost empty", f"{capacity}% left. Shutting down in under a minute unless you plug in the charger.")
        elif action == "shutdown":
            if a.dry_run:
                print("dry run: would power off now", flush=True)
                return
            subprocess.run(["systemctl", "poweroff"], check=False)
            time.sleep(120)
        time.sleep(a.interval)


if __name__ == "__main__":
    sys.exit(main())
