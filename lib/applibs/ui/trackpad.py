# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The board's screen as a trackpad for the second screen, in Split.

Slide a finger and a pointer moves on the big screen, as on a laptop's
trackpad: the pointer goes as far as the finger, more when it moves fast.
A tap clicks where the pointer is. Two fingers scroll what's under it, and
so does a finger on the strip down the right edge, for a screen that reports
one finger at a time and for a mouse.

`applibs.ui.split` shows it; an app asks for it with
``scope.control.show("trackpad")``.
"""

import lvgl as lv
from multimer import ticks_diff, ticks_ms

#: A touch shorter than this, in ms, that moves less than `TAP_PX`, clicks.
TAP_MS = 300
TAP_PX = 12
#: How far the pointer goes for a finger's pixel at a walk, and how much
#: further once the finger moves `FAST_PX` pixels between two reads.
GAIN = 1.0
FAST_PX = 10
FAST_GAIN = 2.0
#: A move between two reads longer than the trackpad's width over this is
#: a stale starting point, not a finger moving.
JUMP_SHARE = 3
#: How far a scroll goes for a finger's pixel.
SCROLL_GAIN = 2
#: The scroll strip's width, as a share of the trackpad's.
STRIP_PCT = 14
#: The pointer's size on the big screen, in pixels.
POINTER_PX = 22
#: How often LVGL reads the pointer, in ms.
READ_MS = 10

PAD = 0x151B28
STRIP = 0x1E2636
MUTED = 0x8A94A8


def _plain(obj):
    obj.remove_style_all()
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    obj.remove_flag(lv.obj.FLAG.SCROLL_CHAIN_HOR)
    obj.remove_flag(lv.obj.FLAG.SCROLL_CHAIN_VER)
    obj.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
    return obj


def fingers(devices):
    """How many fingers the board's touch panel has down now: the most any
    device in *devices* reports in its ``points``. 0 or 1 where none
    reports more than one."""
    n = 0
    for dev in devices:
        points = getattr(dev, "points", None)
        if points:
            n = max(n, len(points))
    return n


def scroll_target(obj, dx, dy):
    """The object a scroll of *dx*, *dy* moves: *obj* or the nearest parent
    that scrolls and has room that way, or None."""
    while obj is not None:
        if obj.has_flag(lv.obj.FLAG.SCROLLABLE):
            if (dy > 0 and obj.get_scroll_top() > 0) or (dy < 0 and obj.get_scroll_bottom() > 0):
                return obj
            if (dx > 0 and obj.get_scroll_left() > 0) or (dx < 0 and obj.get_scroll_right() > 0):
                return obj
        obj = obj.get_parent()
    return None


class Trackpad:
    """A relative pointer on the second screen, driven from the board's.

    Args:
        control (applibs.ui.split.Control): what it's the surface of: its
            ``room`` on the board's screen and its ``display``.
    """

    def __init__(self, control):
        self.control = control
        disp = control.display
        self.width = disp.get_horizontal_resolution()
        self.height = disp.get_vertical_resolution()
        #: Where the pointer is on the second screen.
        self.x, self.y = self.width // 2, self.height // 2
        #: Clicks and scrolls made, for whoever watches.
        self.clicks = 0
        self.scrolls = 0
        self._fx, self._fy = float(self.x), float(self.y)
        self._pending = []  # presses and releases LVGL hasn't read yet
        self._down = False
        self._last = None   # where the finger was at the last read
        self._t0 = 0
        self._travel = 0
        self._scrolling = False
        app = getattr(control.scope, "app", None)
        self._devices = list(getattr(app, "devices", ()) or ())
        self.cursor = self.pointer = None
        self._build(control.room)
        self._make_pointer(disp)

    # -- the board's side ---------------------------------------------------------

    def _build(self, room):
        pad = _plain(lv.obj(room))
        pad.set_size(lv.pct(100), lv.pct(100))
        pad.set_style_bg_color(lv.color_hex(PAD), 0)
        pad.set_style_bg_opa(lv.OPA.COVER, 0)
        pad.add_flag(lv.obj.FLAG.CLICKABLE)
        pad.add_flag(lv.obj.FLAG.PRESS_LOCK)
        hint = lv.label(pad)
        hint.set_width(lv.pct(100 - STRIP_PCT - 8))
        hint.set_long_mode(lv.label.LONG_MODE.WRAP)
        hint.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        hint.set_style_text_color(lv.color_hex(MUTED), 0)
        where = self.control.where or "The second screen"
        hint.set_text("%s\n\nSlide to move the pointer, tap to click.\nTwo fingers, or the right edge, scroll." % where)
        hint.align(lv.ALIGN.CENTER, -lv.dpx(20), 0)
        strip = _plain(lv.obj(pad))
        strip.set_size(lv.pct(STRIP_PCT), lv.pct(100))
        strip.align(lv.ALIGN.RIGHT_MID, 0, 0)
        strip.set_style_bg_color(lv.color_hex(STRIP), 0)
        strip.set_style_bg_opa(lv.OPA.COVER, 0)
        strip.add_flag(lv.obj.FLAG.CLICKABLE)
        strip.add_flag(lv.obj.FLAG.PRESS_LOCK)
        arrows = lv.label(strip)
        arrows.set_text(lv.SYMBOL.UP + "\n\n" + lv.SYMBOL.DOWN)
        arrows.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        arrows.set_style_text_color(lv.color_hex(MUTED), 0)
        arrows.center()
        for obj, scrolls in ((pad, False), (strip, True)):
            obj.add_event_cb(lambda e, s=scrolls: self._touched(e, s), lv.EVENT.ALL, None)
        self.pad = pad
        self.strip = strip
        self._pad_w = max(1, room.get_width() or lv.display_get_default().get_horizontal_resolution())

    def _touched(self, e, strip):
        code = e.get_code()
        if code == lv.EVENT.PRESSED:
            p = self._point()
            if p is None:
                return
            self._last = p
            self._t0 = ticks_ms()
            self._travel = 0
            self._scrolling = strip
        elif code == lv.EVENT.PRESSING:
            p = self._point()
            if p is None or self._last is None:
                return
            dx, dy = p[0] - self._last[0], p[1] - self._last[1]
            self._last = p
            if not dx and not dy:
                return
            if abs(dx) + abs(dy) > self._pad_w // JUMP_SHARE:
                # Further than a finger goes between two reads: where the
                # press began was stale (a mouse pressed where it last
                # moved). Start from here.
                return
            self._travel += abs(dx) + abs(dy)
            if self._scrolling or fingers(self._devices) > 1:
                self._scrolling = True
                self.scroll(dx * SCROLL_GAIN, dy * SCROLL_GAIN)
            else:
                self.move(dx, dy)
        elif code == lv.EVENT.RELEASED:
            quick = ticks_diff(ticks_ms(), self._t0) < TAP_MS
            if quick and self._travel < TAP_PX and not self._scrolling:
                self.click()
            self._last = None
            self._scrolling = False
        elif code == lv.EVENT.PRESS_LOST:
            self._last = None
            self._scrolling = False

    def _point(self):
        indev = lv.indev_active()
        if indev is None or indev.get_type() != lv.INDEV_TYPE.POINTER:
            return None
        if self.cursor is not None and indev.get_cursor() == self.cursor:
            return None  # its own pointer, on the board's screen: it would click itself forever
        p = lv.point_t()
        indev.get_point(p)
        return p.x, p.y

    # -- the second screen's side ----------------------------------------------

    def _make_pointer(self, disp):
        cursor = _plain(lv.obj(disp.get_layer_sys()))
        cursor.set_size(POINTER_PX, POINTER_PX)
        cursor.set_style_radius(lv.RADIUS_CIRCLE, 0)
        cursor.set_style_bg_color(lv.color_white(), 0)
        cursor.set_style_bg_opa(lv.OPA._80, 0)
        cursor.set_style_border_color(lv.color_black(), 0)
        cursor.set_style_border_width(3, 0)
        cursor.remove_flag(lv.obj.FLAG.CLICKABLE)
        indev = lv.indev_create()
        indev.set_type(lv.INDEV_TYPE.POINTER)
        # Bound to the second screen before the cursor: LVGL puts the
        # cursor on the system layer of the indev's display.
        indev.set_display(disp)
        indev.set_read_cb(self._read)
        indev.set_cursor(cursor)
        timer = indev.get_read_timer()
        if timer is not None:
            timer.set_period(READ_MS)
        self.cursor = cursor
        self.pointer = indev

    def move(self, dx, dy):
        """Move the pointer for a finger that moved *dx*, *dy* on the board."""
        gain = GAIN * self.width / self._pad_w
        if abs(dx) + abs(dy) >= FAST_PX:
            gain *= FAST_GAIN
        self._fx = max(0.0, min(self.width - 1.0, self._fx + dx * gain))
        self._fy = max(0.0, min(self.height - 1.0, self._fy + dy * gain))
        self.x, self.y = int(self._fx), int(self._fy)

    def click(self):
        """Click where the pointer is: a press and a release, each read once."""
        self._pending.append(True)
        self._pending.append(False)
        self.clicks += 1

    def scroll(self, dx, dy):
        """Scroll what's under the pointer by *dx*, *dy*, as the fingers go:
        content follows them. Returns what scrolled, or None."""
        disp = self.control.display
        p = lv.point_t()
        p.x, p.y = self.x, self.y
        # A popup on the top layer is under the pointer before the screen is.
        under = None
        top = disp.get_layer_top()
        if top is not None:
            under = lv.indev_search_obj(top, p)
            if under is not None and under == top:
                under = None
        if under is None:
            screen = disp.get_screen_active()
            if screen is not None:
                under = lv.indev_search_obj(screen, p)
        target = scroll_target(under, dx, dy)
        if target is None:
            return None
        target.scroll_by(int(dx), int(dy), False)
        self.scrolls += 1
        return target

    def _read(self, indev, data):
        # One press or release a read, so LVGL sees a quick click's press.
        if self._pending:
            self._down = self._pending.pop(0)
            data.continue_reading = bool(self._pending)
        data.point.x = self.x
        data.point.y = self.y
        data.state = lv.INDEV_STATE.PRESSED if self._down else lv.INDEV_STATE.RELEASED

    def close(self):
        """Take the pointer off the second screen. The board's side goes
        with the room it's in."""
        if self.pointer is not None:
            self.pointer.delete()
            self.pointer = None
        if self.cursor is not None:
            self.cursor.delete()
            self.cursor = None
