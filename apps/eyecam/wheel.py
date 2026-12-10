# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The main menu: seven icons on a wheel, a port of the factory's
``lv_scroll_create`` and its two scroll callbacks.

A round-clipped column scrolls vertically and snaps to its centre. On each
scroll every item slides left along an arc of radius 7/10 of the height and
goes back to the base size; the one nearest the centre grows 2.3 times and
its icon to zoom 144, shifted 80 px left. When a scroll ends the name label
moves to that item's own offset. The scrolling, snapping and picking are
the shared wheel's; this file gives it the factory's look.
"""

import math

import lvgl as lv
from applibs.ui import wheel

from . import assets

NAMES = ("CAMERA", "INTERVAL CAM", "VIDEO MODE", "AI DETECT", "ALBUM", "USB DISK", "SETTINGS")
ICONS = ("camera_big", "interval_big", "video_big", "ai_detect", "album_big", "usb_big", "settings_big")
BASE_ZOOM = 60
BTN_ZOOM = 2.3
IMG_ZOOM = 2.4
IMG_OFFSET = -80
LABEL_AT = {
    "CAMERA": (-9, 50),
    "INTERVAL CAM": (-12, 45),
    "VIDEO MODE": (-9, 45),
    "ALBUM": (-9, 55),
    "USB DISK": (-7, 60),
    "SETTINGS": (-9, 60),
}  # AI DETECT keeps wherever the label was


class Wheel(wheel.Wheel):
    def __init__(self, canvas):
        self.scrolling = False
        self.icons = []
        self.chosen_i = 0

        def make(b, i):
            # The factory's lv_btn, styled clear; a plain obj stays out of the key group.
            b.set_style_bg_opa(0, 0)
            b.set_style_border_opa(0, 0)
            b.set_style_border_width(0, 0)
            b.set_style_shadow_width(0, 0)
            b.set_width(lv.pct(100))
            b.set_height(30)
            im = lv.image(b)
            im.set_src(assets.image(ICONS[i]))
            im.align(lv.ALIGN.CENTER, 0, 0)
            im.set_scale(BASE_ZOOM)
            im.add_flag(lv.obj.FLAG.FLOATING)
            self.icons.append(im)

        super().__init__(canvas, 240, 240, len(ICONS), make, pad=10, bare=False)
        cont = self.cont
        cont.align(lv.ALIGN.CENTER, -65, 0)
        cont.set_style_radius(lv.RADIUS_CIRCLE, 0)
        cont.set_style_clip_corner(True, 0)
        cont.set_style_bg_opa(0, 0)
        cont.set_style_border_opa(0, 0)

        info = lv.label(canvas)
        info.set_style_text_font(assets.montserrat(16), 0)
        info.set_style_text_color(lv.color_hex(0x000000), 0)
        info.align(lv.ALIGN.CENTER, 3, 50)
        info.set_text("")
        self.info = info

        cont.update_layout()
        self.btn_w = self.items[-1].get_width()
        self.btn_h = self.items[-1].get_height()
        self.start(0)
        info.set_text(NAMES[0])
        self.scrolling = False

    def _grow(self, i):
        self.items[i].set_size(int(self.btn_w * BTN_ZOOM), int(self.btn_h * BTN_ZOOM))
        im = self.icons[i]
        im.set_scale(int(BASE_ZOOM * IMG_ZOOM))
        im.set_pos(IMG_OFFSET, 0)

    def _reset(self, i):
        self.items[i].set_size(self.btn_w, self.btn_h)
        im = self.icons[i]
        im.set_scale(BASE_ZOOM)
        im.align(lv.ALIGN.CENTER, 0, 0)

    def place(self, i, dy, middle):
        if not hasattr(self, "btn_w"):
            return  # still being built
        self.scrolling = True
        r = self.cont.get_height() * 7 // 10
        x = r if dy >= r else int(math.sqrt(r * r - dy * dy)) - r
        b = self.items[i]
        b.set_style_translate_x(x, 0)
        mapped = 255 if x >= r else (0 if x <= 0 else 255 * x // r)  # lv_map(x, 0, r, 0, 255)
        b.set_style_opa(255 - mapped, 0)
        if middle:
            self._grow(i)
        else:
            self._reset(i)

    def settled(self, best):
        self.chosen_i = best
        name = NAMES[best]
        self.info.set_text(name)
        if self.on_main():
            self.info.remove_flag(lv.obj.FLAG.HIDDEN)
        if name in LABEL_AT:
            self.info.align(lv.ALIGN.CENTER, *LABEL_AT[name])
        self.items[best].scroll_to_view(True)
        self.scrolling = False

    def on_main(self):
        return True  # replaced by the controller

    def step(self, dy):
        """Up (+40) or down (-40), as the factory's buttons scroll it."""
        self.cont.scroll_by(0, dy, True)
        self.cont.send_event(lv.EVENT.SCROLL, None)
        self.info.add_flag(lv.obj.FLAG.HIDDEN)

    def chosen(self):
        return NAMES[self.chosen_i]
