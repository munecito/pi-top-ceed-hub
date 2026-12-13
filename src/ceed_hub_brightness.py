#!/usr/bin/env python3
"""Screen Brightness: a small GTK window to control the pi-top v1 hub backlight
through the ceed-hub service."""
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

sys.path.insert(0, "/usr/lib/ceed-hub")
from ceed_hub import ServiceError, send  # noqa: E402


class BrightnessWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="Screen Brightness")
        self.set_border_width(12)
        self.set_default_size(360, -1)
        self.set_resizable(False)
        self.set_icon_name("display-brightness-symbolic")
        self._updating = False

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(box)

        row = Gtk.Box(spacing=8)
        row.pack_start(Gtk.Image.new_from_icon_name("display-brightness-symbolic",
                                                    Gtk.IconSize.BUTTON), False, False, 0)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 10, 1)
        self.scale.set_digits(0)
        self.scale.set_round_digits(0)
        # Clicking the trough moves one "page". Make that one level, as GTK's
        # default of 10 x step jumps straight to the end of the range.
        self.scale.get_adjustment().set_page_increment(1)
        self.scale.set_hexpand(True)
        for mark in range(1, 11):
            self.scale.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        self.scale.connect("value-changed", self.on_scale)
        row.pack_start(self.scale, True, True, 0)
        box.pack_start(row, False, False, 0)

        buttons = Gtk.Box(spacing=8)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: self.close())
        buttons.pack_end(close, False, False, 0)
        box.pack_start(buttons, False, False, 0)

        self.message = Gtk.Label(xalign=0)
        box.pack_start(self.message, False, False, 0)

        self.refresh()
        GLib.timeout_add_seconds(2, self.refresh)

    def call(self, words):
        try:
            reply = send(words)
            self.message.set_text("")
            return reply
        except (ServiceError, OSError) as exc:
            self.message.set_text("ceed-hub: %s" % exc)
            return None

    def refresh(self):
        reply = self.call(["status"])
        if reply and reply.get("brightness") is not None:
            self._updating = True
            self.scale.set_value(max(1, reply["brightness"]))
            self._updating = False
        return True

    def on_scale(self, scale):
        if not self._updating:
            self.call(["brightness", str(int(scale.get_value()))])


def main():
    win = BrightnessWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
