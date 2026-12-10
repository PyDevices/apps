# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Quick settings: the panel that drops down from the bar.

It holds a Brightness slider on a board that can dim its screen
(`applibs.app.backlight`), a Volume slider where the board's audio plays at the
device's volume (`applibs.app.volume`), and buttons for Connections (the picker)
and Settings. A slider works as you drag and is saved when your finger
lifts. Tap outside the panel, or the bar's button again, to close it.

The bar opens it: the chevron at the full bar's right edge, or a tap on the
compact cap. A device with neither slider has no quick settings
(`available` is False), and the cap opens the picker straight away, as it
always did. The Shell makes one::

    shell.open_quick()

While it's open every keypad and encoder works it (`applibs.app.keys.focus`).
"""

import lvgl as lv
from icons import lvgl as lvicons

from applibs.app import backlight, keys, scope, shell, volume

WIDTH = 320          # the panel's width on a wide screen; narrower, the whole width
ROW = 44             # a finger's height
BACKGROUND = 0x202020
FOREGROUND = 0xFFFFFF
ACCENT = 0x2196F3


def sliders():
    """The sliders this device has, ``["brightness", "volume"]`` or fewer."""
    out = []
    if backlight.can_dim():
        out.append("brightness")
    if volume.can_set():
        out.append("volume")
    return out


def available():
    """Whether this device has anything for quick settings to set."""
    return bool(sliders())


def _plain(obj):
    obj.set_style_bg_opa(lv.OPA.TRANSP, 0)
    obj.set_style_border_width(0, 0)
    obj.set_style_pad_all(0, 0)
    obj.set_style_radius(0, 0)
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj


class QuickSettings:
    """The panel, under a bar *top* px tall, made hidden.

    Args:
        top (int): how far down the screen the panel starts: the bar's height.
        on_connections: called after the panel closes when Connections is
            tapped; no button when None.
        on_settings: the same for Settings.
        parent: what it goes on; the Shell's top layer when None.
    """

    def __init__(self, top=0, on_connections=None, on_settings=None, parent=None):
        self.group = lv.group_create()
        self.rows = {}   # name -> slider
        self.said = None
        parent = parent if parent is not None else shell.layer_top()
        sw = lv.display_get_default().get_horizontal_resolution()

        # A clear backdrop over the screen: a tap outside the panel closes it.
        back = _plain(lv.obj(parent))
        back.set_size(lv.pct(100), lv.pct(100))
        back.add_flag(lv.obj.FLAG.CLICKABLE)
        back.add_flag(lv.obj.FLAG.HIDDEN)
        back.add_event_cb(lambda e: self.close(), lv.EVENT.CLICKED, None)
        scope.keep(back)   # it outlives the app running when it was first opened
        self.root = back

        panel = lv.obj(back)
        if shell.is_round():
            # Inside the circle: narrower, and down from the top's curve.
            sh = lv.display_get_default().get_vertical_resolution()
            panel.set_size(sw * 3 // 4, lv.SIZE_CONTENT)
            panel.align(lv.ALIGN.TOP_MID, 0, max(top, sh // 6))
        else:
            panel.set_size(sw if sw < WIDTH * 3 // 2 else WIDTH, lv.SIZE_CONTENT)
            panel.align(lv.ALIGN.TOP_RIGHT, 0, top)
        panel.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
        panel.set_style_bg_opa(lv.OPA.COVER, 0)
        panel.set_style_border_width(0, 0)
        panel.set_style_radius(8, 0)
        panel.set_style_pad_all(8, 0)
        panel.set_style_pad_row(4, 0)
        panel.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        panel.remove_flag(lv.obj.FLAG.SCROLLABLE)
        panel.add_flag(lv.obj.FLAG.CLICKABLE)   # a tap on the panel isn't a tap outside it
        self.panel = panel

        if backlight.can_dim():
            self._slider("brightness", "brightness_6", backlight.LOW, backlight.FULL,
                         backlight.level, backlight.set_level)
        if volume.can_set():
            self._slider("volume", "volume_up", volume.LOW, volume.FULL,
                         volume.current, volume.set_level)
        self.said = lv.label(panel)
        self.said.set_style_text_color(lv.color_hex(0xA0A0A0), 0)
        self.said.add_flag(lv.obj.FLAG.HIDDEN)   # only for a level that couldn't be saved

        self.buttons = {}
        if on_connections is not None or on_settings is not None:
            row = _plain(lv.obj(panel))
            row.set_size(lv.pct(100), lv.SIZE_CONTENT)
            row.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)   # one under the other on a narrow screen
            row.set_style_pad_row(4, 0)
            row.set_flex_align(lv.FLEX_ALIGN.END, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
            row.set_style_pad_column(8, 0)
            if on_connections is not None:
                self._button(row, "connections", "tune", "Connections", on_connections)
            if on_settings is not None:
                self._button(row, "settings", "settings", "Settings", on_settings)

    def _slider(self, name, icon_name, lo, hi, now, put):
        row = _plain(lv.obj(self.panel))
        row.set_size(lv.pct(100), ROW)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        row.set_style_pad_column(12, 0)
        lvicons.image(row, icon_name, 24, lv.color_hex(FOREGROUND))
        s = lv.slider(row)
        s.set_range(lo, hi)
        s.set_flex_grow(1)
        s.set_style_bg_color(lv.color_hex(ACCENT), lv.PART.INDICATOR)
        s.set_style_bg_color(lv.color_hex(ACCENT), lv.PART.KNOB)
        s.set_ext_click_area(12)
        s.set_value(now(), False)

        def moved(e):
            put(s.get_value(), save=False)

        def released(e):
            self._said(put(s.get_value()))

        s.add_event_cb(moved, lv.EVENT.VALUE_CHANGED, None)
        s.add_event_cb(released, lv.EVENT.RELEASED, None)
        self.group.add_obj(s)
        self.rows[name] = s
        return s

    def _button(self, row, name, icon_name, text, then):
        b = lv.button(row)
        b.set_height(ROW - 8)
        b.set_style_shadow_width(0, 0)
        b.set_flex_flow(lv.FLEX_FLOW.ROW)
        b.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        b.set_style_pad_column(4, 0)
        b.set_style_pad_hor(8, 0)
        lvicons.image(b, icon_name, 20, lv.color_hex(FOREGROUND))
        lv.label(b).set_text(text)

        def tapped(e):
            self.close()
            then()

        b.add_event_cb(tapped, lv.EVENT.CLICKED, None)
        self.group.add_obj(b)
        self.buttons[name] = b
        return b

    def _said(self, failed):
        if failed:
            self.said.set_text(failed)
            self.said.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.said.add_flag(lv.obj.FLAG.HIDDEN)

    def is_open(self):
        return not self.root.has_flag(lv.obj.FLAG.HIDDEN)

    def open(self):
        """Drop the panel down over everything, its sliders where the levels are now."""
        if "brightness" in self.rows:
            self.rows["brightness"].set_value(backlight.level(), False)
        if "volume" in self.rows:
            self.rows["volume"].set_value(volume.current(), False)
        if not self.is_open():
            keys.focus(self.group)
        self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        self.root.move_foreground()

    def close(self):
        """Put the panel away; what was set stays set."""
        if self.is_open():
            keys.release(self.group)
        self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def toggle(self):
        """Open it, or close it when it's open: what the bar's button does."""
        if self.is_open():
            self.close()
        else:
            self.open()
