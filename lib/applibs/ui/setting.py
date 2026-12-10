# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""One setting on one row: its name, and a switch, slider, choice or value.

A row is as wide as its parent and as tall as a finger. Changing the control
calls *on_change* with the new value; `SettingRow.set` moves the control
without calling it, for a value that changed somewhere else::

    from applibs.ui.setting import SettingRow

    SettingRow(col, "Wi-Fi", "switch", True, on_change=wifi.active)
    SettingRow(col, "Brightness", "slider", 80, on_change=backlight.set, lo=5, hi=100)
    SettingRow(col, "Units", "choice", "Metric", on_change=units.set, options=("Metric", "Imperial"))
    SettingRow(col, "Version", "value", "1.2.0")

A ``"choice"`` row shows what's chosen and opens `applibs.ui.choice` to
change it. A ``"value"`` row only shows its text, and calls *on_change* with
None when it's tapped, when it's given one.
"""

import lvgl as lv
from . import look as ui

KINDS = ("switch", "slider", "choice", "value")
HEIGHT = 48  # a finger's height


class SettingRow:
    """A row on *parent* named *text*, with a control of *kind* holding *value*."""

    def __init__(self, parent, text, kind="value", value=None, on_change=None, options=(), lo=0, hi=100,
                 font=None):
        if kind not in KINDS:
            raise ValueError("a setting row is one of %s, not %r" % (", ".join(KINDS), kind))
        self.kind = kind
        self.on_change = on_change
        self.options = tuple(options)
        self.text = text
        font = ui.font if font is None else font
        row = lv.obj(parent)
        ui.plain(row)
        row.set_size(lv.pct(100), HEIGHT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        row.set_style_pad_column(12, 0)
        self.row = row
        self.name = ui.label(row, text, font, ui.WHITE)
        self.name.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.name.set_flex_grow(1)
        self.value = value
        if kind == "switch":
            c = lv.switch(row)
            c.set_style_bg_color(ui.ACCENT, lv.PART.INDICATOR | lv.STATE.CHECKED)
            c.add_event_cb(lambda e: self._changed(c.has_state(lv.STATE.CHECKED)), lv.EVENT.VALUE_CHANGED, None)
        elif kind == "slider":
            c = lv.slider(row)
            c.set_range(lo, hi)
            c.set_width(lv.pct(45))
            c.set_style_bg_color(ui.ACCENT, lv.PART.INDICATOR)
            c.set_style_bg_color(ui.ACCENT, lv.PART.KNOB)
            c.add_event_cb(lambda e: self._changed(c.get_value()), lv.EVENT.VALUE_CHANGED, None)
        else:
            c = ui.label(row, "", font, ui.MUTED if kind == "value" else ui.ACCENT)
            if kind == "choice" or on_change is not None:
                row.add_flag(lv.obj.FLAG.CLICKABLE)
                row.add_event_cb(lambda e: self._tapped(), lv.EVENT.CLICKED, None)
        self.control = c
        self.set(value)

    def set(self, value):
        """Show *value*, without calling *on_change*."""
        self.value = value
        c = self.control
        if self.kind == "switch":
            if value:
                c.add_state(lv.STATE.CHECKED)
            else:
                c.remove_state(lv.STATE.CHECKED)
        elif self.kind == "slider":
            c.set_value(int(value or 0), False)
        else:
            c.set_text("" if value is None else str(value))

    def _changed(self, value):
        self.value = value
        if self.on_change is not None:
            self.on_change(value)

    def _tapped(self):
        if self.kind == "value":
            self.on_change(None)
            return
        from . import choice

        def chosen(option):
            self.set(option)
            self._changed(option)

        choice.choose(self.text, self.options, self.value, chosen)
