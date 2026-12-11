# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The card a ringing alarm shows over whatever app is open.

`applibs.time.alarms` makes it the first time an alarm rings, on the board's top
layer, so it covers the running app without stopping it, and keeps it
across app switches. It shows a bell, the alarm's time and label, and two
buttons: Snooze and Stop. Snooze rings again in 9 minutes. A keypad or an
encoder reaches both buttons while it's open. The status bar's bell brings
it back after something hid it.
"""

import lvgl as lv
from icons import lvgl as lvicons

from applibs.app import keys, scope, shell
from applibs.ui.theme import DARK

BG = DARK["BG"]  # the screen's colour under every app
SNOOZE = lv.palette_main(lv.PALETTE.TEAL)
STOP = lv.palette_main(lv.PALETTE.AMBER)


def _font(*sizes):
    for s in sizes:
        f = getattr(lv, "font_montserrat_%d" % s, None)
        if f is not None:
            return f
    return lv.font_get_default()


class Card:
    """The ringing card, made hidden; `open` shows it.

    Args:
        service: the `applibs.time.alarms.Alarms` whose ``snooze`` and ``dismiss``
            its buttons call.
        parent: what it covers; the board's top layer when None.
    """

    def __init__(self, service, parent=None):
        self.service = service
        self.group = lv.group_create()
        parent = parent if parent is not None else shell.layer_top()
        disp = shell.board_display()
        w, h = disp.get_horizontal_resolution(), disp.get_vertical_resolution()
        small = min(w, h) < 320 or shell.is_round()

        root = lv.obj(parent)
        root.set_size(lv.pct(100), lv.pct(100))
        root.set_style_radius(0, 0)
        root.set_style_border_width(0, 0)
        root.set_style_bg_color(lv.color_hex(BG), 0)
        root.set_style_bg_opa(lv.OPA.COVER, 0)
        root.set_style_pad_all(8, 0)
        root.set_style_pad_row(4 if small else 12, 0)
        root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        root.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        root.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        root.add_flag(lv.obj.FLAG.HIDDEN)
        # It outlives the app running when it first rang.
        scope.keep(root)
        self.root = root

        lvicons.image(root, "alarm", 40 if small else 64, STOP)
        self.time = lv.label(root)
        self.time.set_style_text_font(_font(48, 40, 36, 32, 28), 0)
        self.time.set_style_text_color(lv.color_white(), 0)
        self.label = lv.label(root)
        self.label.set_style_text_font(_font(20, 18, 16) if small else _font(28, 26, 24, 22), 0)
        self.label.set_style_text_color(lv.color_white(), 0)
        self.label.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.label.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.label.set_width(int(w * (0.7 if shell.is_round() else 0.9)))

        row = lv.obj(root)
        row.set_size(lv.pct(100), lv.SIZE_CONTENT)
        row.set_style_bg_opa(lv.OPA.TRANSP, 0)
        row.set_style_border_width(0, 0)
        row.set_style_pad_all(0, 0)
        row.set_style_pad_column(12 if small else 24, 0)
        row.remove_flag(lv.obj.FLAG.SCROLLABLE)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        bw = min(200, (w - 48) // 2) if not shell.is_round() else int(w * 0.32)
        bh = 52 if small else 72
        font = _font(20, 18, 16) if small else _font(28, 26, 24, 22)
        self.snooze_button = self._button(row, "Snooze", SNOOZE, bw, bh, font, service.snooze)
        self.stop_button = self._button(row, "Stop", STOP, bw, bh, font, service.dismiss)

    def _button(self, parent, text, color, w, h, font, action):
        b = lv.button(parent)
        b.set_size(w, h)
        b.set_style_bg_color(color, 0)
        b.set_style_radius(14, 0)
        lbl = lv.label(b)
        lbl.set_text(text)
        lbl.set_style_text_font(font, 0)
        lbl.set_style_text_color(lv.color_hex(BG), 0)
        lbl.center()
        b.add_event_cb(lambda e: action(), lv.EVENT.CLICKED, None)
        self.group.add_obj(b)
        return b

    def is_open(self):
        return not self.root.has_flag(lv.obj.FLAG.HIDDEN)

    def open(self, ring):
        """Show *ring* (``{"time", "label"}``) over everything."""
        self.time.set_text(ring["time"])
        self.label.set_text(ring.get("label") or "Alarm")
        if not self.is_open():
            # Every keypad and encoder works the card while it's open.
            keys.focus(self.group)
        self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        self.root.move_foreground()

    def close(self):
        """Hide it."""
        if self.is_open():
            keys.release(self.group)
        self.root.add_flag(lv.obj.FLAG.HIDDEN)
