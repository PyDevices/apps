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

KINDS = ("switch", "slider", "choice", "value", "dropdown")
HEIGHT = 48  # a finger's height


class SettingRow:
    """A row on *parent* named *text*, with a control of *kind* holding *value*.

    Use empty *text* for a control without a name. *subtitle* wraps below the
    name, or beside the control by itself. *icon* adds a Material symbol.
    *disabled* locks the control. A slider calls *on_release(value)* on release.
    A dropdown takes (key, label) pairs and reports the selected key.
    """

    def __init__(self, parent, text, kind="value", value=None, on_change=None, options=(), lo=0, hi=100,
                 font=None, subtitle=None, disabled=False, on_release=None, icon=None):
        if kind not in KINDS:
            raise ValueError("a setting row is one of %s, not %r" % (", ".join(KINDS), kind))
        self.kind = kind
        self.on_change = on_change
        self.options = tuple(options)
        self.text = text
        font = ui.font if font is None else font
        row = lv.obj(parent)
        ui.plain(row)
        row.set_size(lv.pct(100), HEIGHT if subtitle is None else lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        row.set_style_pad_column(12, 0)
        self.row = row
        self.name = None
        if icon is not None:
            from . import symbols
            symbols.image(row, icon, 24, ui.WHITE)
        if text:
            self.name = ui.label(row, text, font, ui.WHITE)
            self.name.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.subtitle = None
        if subtitle is not None:
            col = row
            if text:
                col = ui.plain(lv.obj(row))
                col.remove_flag(lv.obj.FLAG.CLICKABLE)  # a tap on the text is the row's
                col.set_size(1, lv.SIZE_CONTENT)
                col.set_flex_grow(1)
                col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
                self.name.set_parent(col)
                self.name.set_width(lv.pct(100))
                col.set_style_pad_row(2, 0)
            self.subtitle = ui.label(col, subtitle, ui.small, ui.MUTED)
            self.subtitle.set_long_mode(lv.label.LONG_MODE.WRAP)
            if text:
                self.subtitle.set_width(lv.pct(100))
            else:
                self.subtitle.set_flex_grow(1)
        elif self.name is not None:
            self.name.set_flex_grow(1)
        self.value = value
        if kind == "switch":
            c = lv.switch(row)
            c.set_ext_click_area(8)
            c.set_style_bg_color(ui.ACCENT, lv.PART.INDICATOR | lv.STATE.CHECKED)
            c.add_event_cb(lambda e: self._changed(c.has_state(lv.STATE.CHECKED)), lv.EVENT.VALUE_CHANGED, None)
        elif kind == "slider":
            c = lv.slider(row)
            c.set_range(lo, hi)
            if not text and subtitle is None:
                c.set_flex_grow(1)
            else:
                c.set_width(lv.pct(45))
            c.set_ext_click_area(12)
            c.set_style_bg_color(ui.ACCENT, lv.PART.INDICATOR)
            c.set_style_bg_color(ui.ACCENT, lv.PART.KNOB)
            c.add_event_cb(lambda e: self._changed(c.get_value()), lv.EVENT.VALUE_CHANGED, None)
            if on_release is not None:
                def released(e):
                    if not c.has_state(lv.STATE.DISABLED):
                        on_release(c.get_value())

                c.add_event_cb(released, lv.EVENT.RELEASED, None)
        elif kind == "dropdown":
            c = lv.dropdown(row)
            if text:
                c.set_width(lv.pct(45))
            else:
                c.set_flex_grow(1)
            c.add_event_cb(lambda e: self._changed(self.options[c.get_selected()][0]) if self.options else None,
                           lv.EVENT.VALUE_CHANGED, None)
        else:
            c = ui.label(row, "", font, ui.MUTED if kind == "value" else ui.ACCENT)
            if kind == "choice" or on_change is not None:
                row.add_flag(lv.obj.FLAG.CLICKABLE)
                row.add_event_cb(lambda e: self._tapped(), lv.EVENT.CLICKED, None)
        self.control = c
        if disabled:
            c.add_state(lv.STATE.DISABLED)
            row.add_state(lv.STATE.DISABLED)
        if kind == "dropdown":
            self.set_options(self.options, value)
        else:
            self.set(value)

    def set_options(self, options, value=None):
        """Replace a dropdown's (key, label) pairs and show *value* if present."""
        self.options = tuple(options)
        self.control.set_options("\n".join(label for _, label in self.options))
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
        elif self.kind == "dropdown":
            for i, (key, _) in enumerate(self.options):
                if key == value:
                    c.set_selected(i)
                    break
            if self.options:
                self.value = self.options[c.get_selected()][0]
        else:
            c.set_text("" if value is None else str(value))

    def _changed(self, value):
        if self.control.has_state(lv.STATE.DISABLED):
            return
        self.value = value
        if self.on_change is not None:
            self.on_change(value)

    def _tapped(self):
        if self.row.has_state(lv.STATE.DISABLED):
            return
        if self.kind == "value":
            self.on_change(None)
            return
        from . import choice

        def chosen(option):
            self.set(option)
            self._changed(option)

        choice.choose(self.text, self.options, self.value, chosen)
