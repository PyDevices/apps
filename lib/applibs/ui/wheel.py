# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Pick one of a list from a wheel: items on an arc, the middle one large.

A column of items scrolls up and down and snaps one to the middle. As it
scrolls, each item slides along an arc that follows a round screen's edge
and fades the further it is from the middle. A tap on the middle item opens
it, a tap on another brings it to the middle. Keys do the same: up and down
(or left and right) turn the wheel, Enter opens.

`Wheel` scrolls, snaps and picks, and leaves each item's look to `Wheel.place`.
`AppWheel` is the look Clock uses: a disc in each app's colour with its icon,
and the middle app's name and tab beside it.

Example:
    wheel = AppWheel(screen, 240, 240, [("clock", "Clock", "Tools", "schedule", 0x26A69A)], scope.switch)
"""

import math

import lvgl as lv
from applibs.ui import symbols


def arc(r, dy):
    """How far in from the edge an item *dy* pixels from the middle sits, on
    a circle of radius *r*."""
    dy = min(r, dy)
    return r - int(math.sqrt(r * r - dy * dy))


class Wheel:
    """A wheel of *count* items on *parent*, *w* by *h*.

    Each item is an LVGL object as wide as the wheel and *slot* pixels high
    (a quarter of *h* when it's None), handed to *make* as ``make(item, i)``
    to fill in. *on_open* is called with the index of the item to open. Set
    ``on_select`` to hear which item comes to the middle. *pad* is the gap
    between items. A subclass calls `start` once it's ready to draw.

    With *bare* False the wheel and its items keep the LVGL theme's styles,
    and *make* sizes each item itself: for a look ported from elsewhere
    that was drawn on them.
    """

    def __init__(self, parent, w, h, count, make, on_open=None, slot=None, pad=0, bare=True):
        self.count = count
        self.on_open = on_open
        self.on_select = None
        self.selected = -1
        self.target = None  # where a turn is headed, until the wheel stops
        self.w, self.h = w, h
        self.slot = slot if slot is not None else max(40, h // 4)
        cont = lv.obj(parent)
        if bare:
            cont.remove_style_all()
            cont.set_style_pad_top((h - self.slot) // 2, 0)
            cont.set_style_pad_bottom((h - self.slot) // 2, 0)
        cont.set_size(w, h)
        cont.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        cont.set_style_pad_row(pad, 0)
        cont.set_scroll_dir(lv.DIR.VER)
        cont.set_scroll_snap_y(lv.SCROLL_SNAP.CENTER)
        cont.set_scrollbar_mode(lv.SCROLLBAR_MODE.OFF)
        cont.add_event_cb(lambda e: self.arrange(), lv.EVENT.SCROLL, None)
        cont.add_event_cb(lambda e: self._settled(), lv.EVENT.SCROLL_END, None)
        cont.add_event_cb(self._key, lv.EVENT.KEY, None)
        self.cont = cont
        self.items = []
        for i in range(count):
            item = lv.obj(cont)
            if bare:
                item.remove_style_all()
                item.set_size(w, self.slot)
            item.remove_flag(lv.obj.FLAG.SCROLLABLE)
            item.add_flag(lv.obj.FLAG.CLICKABLE)
            item.add_flag(lv.obj.FLAG.GESTURE_BUBBLE)
            item.add_event_cb((lambda i: lambda e: self._tapped(i))(i), lv.EVENT.CLICKED, None)
            make(item, i)
            self.items.append(item)

    def start(self, at=0):
        """Lay the items out with *at* in the middle. A subclass calls this
        at the end of its own ``__init__``, once `place` has what it needs."""
        self.cont.update_layout()
        if self.items:
            self.show(at, False)
        self.arrange()

    def middle(self):
        """The index of the item nearest the middle, or -1 with none."""
        return self._distances()[0]

    def _distances(self):
        a = lv.area_t()
        self.cont.get_coords(a)
        cy = (a.y1 + a.y2) // 2
        best, best_d, dys = -1, 1 << 30, []
        for i, item in enumerate(self.items):
            item.get_coords(a)
            d = abs((a.y1 + a.y2) // 2 - cy)
            dys.append(d)
            if d < best_d:
                best, best_d = i, d
        return best, dys

    def arrange(self):
        """Place every item for where the wheel has scrolled to."""
        best, dys = self._distances()
        for i, dy in enumerate(dys):
            self.place(i, dy, i == best)
        if best != self.selected:
            self.selected = best
            self.selected_changed(best)
            if self.on_select is not None:
                self.on_select(best)

    def place(self, i, dy, middle):
        """Draw item *i*, *dy* pixels from the middle; *middle* is True for
        the one nearest it. This one does nothing: a subclass gives the look."""

    def selected_changed(self, i):
        """Item *i* came to the middle (-1 with none). For a subclass."""

    def settled(self, i):
        """The wheel stopped with item *i* in the middle. For a subclass."""

    def _settled(self):
        self.target = None
        self.arrange()
        self.settled(self.selected)

    def show(self, i, anim=True):
        """Bring item *i* (from 0) to the middle."""
        if not self.items:
            return
        i = max(0, min(i, len(self.items) - 1))
        self.target = i
        self.items[i].scroll_to_view(bool(anim))
        self.arrange()

    def turn(self, n):
        """Turn the wheel *n* items: down for a positive *n*, up for a negative.
        Turns that come faster than the wheel moves add up."""
        self.show((self.selected if self.target is None else self.target) + n)

    def open(self, i):
        if self.on_open is not None and 0 <= i < self.count:
            self.on_open(i)

    def _tapped(self, i):
        if i == self.selected:
            self.open(i)
        else:
            self.show(i)

    def _key(self, e):
        key = e.get_key()
        if key in (lv.KEY.UP, lv.KEY.LEFT, lv.KEY.PREV):
            self.turn(-1)
        elif key in (lv.KEY.DOWN, lv.KEY.RIGHT, lv.KEY.NEXT):
            self.turn(1)
        elif key == lv.KEY.ENTER and self.selected >= 0:
            self.open(self.selected)


class AppWheel(Wheel):
    """Clock's wheel of apps on *parent*, *w* by *h*.

    *apps* is ``[(name, title, category, icon, colour), ...]`` in order,
    where *icon* is a name from the icons package and *colour* a 0xRRGGBB
    number. *on_open* is called with the name of the app to open. *text*
    and *muted* are the LVGL colours of the middle app's name and tab, and
    *font* and *small* their fonts (LVGL's default when None).
    """

    ICON = 32  # the middle disc's icon; the others draw it smaller

    def __init__(self, parent, w, h, apps, on_open, at=0, text=None, muted=None, font=None, small=None):
        self.apps = apps
        white = lv.color_hex(0xFFFFFF)
        text = white if text is None else text
        muted = lv.palette_main(lv.PALETTE.GREY) if muted is None else muted
        font = lv.font_default() if font is None else font
        small = font if small is None else small
        slot = max(40, h // 4)
        narrow = w < 240 and w < h
        self.big = slot - 4
        self.small_d = slot * 3 // 5
        self.r = h // 2  # the arc's radius: the screen's own on a round one
        self.col = w * 3 // 10  # the discs' centre line, left of the middle
        if narrow:
            self.big = min(self.big, w * 2 // 5)
            self.col = w // 4
            font = small
        self.discs = []
        self.icons = []

        def make(item, i):
            disc = lv.obj(item)
            disc.remove_style_all()
            disc.remove_flag(lv.obj.FLAG.CLICKABLE)
            disc.set_style_radius(lv.RADIUS_CIRCLE, 0)
            disc.set_style_bg_color(lv.color_hex(apps[i][4]), 0)
            disc.set_style_bg_opa(lv.OPA.COVER, 0)
            img = symbols.image(disc, apps[i][3], self.ICON, white)
            img.center()
            self.discs.append(disc)
            self.icons.append(img)

        super().__init__(parent, w, h, len(apps), make, lambda i: on_open(apps[i][0]), slot)
        # The middle app's tab and name, right of its disc.
        x = self.col + self.big // 2 + (6 if narrow else 10)
        width = max(40, w - x - (4 if narrow else 12))
        self.tab = self._label(parent, small, muted, width)
        self.name = self._label(parent, font, text, width)
        self.name.set_height(font.line_height if narrow else 2 * font.line_height)
        self.tab.set_pos(x, h // 2 - font.line_height // 2 - small.line_height - 2)
        self.name.set_pos(x, h // 2 - font.line_height // 2)
        self.start(at)

    @staticmethod
    def _label(parent, font, color, width):
        lbl = lv.label(parent)
        lbl.set_text("")
        lbl.set_style_text_font(font, 0)
        lbl.set_style_text_color(color, 0)
        lbl.set_width(width)
        lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
        lbl.remove_flag(lv.obj.FLAG.CLICKABLE)
        return lbl

    def place(self, i, dy, middle):
        r = self.r
        dy = min(r, dy)
        d = self.big if middle else self.small_d
        disc = self.discs[i]
        disc.set_size(d, d)
        disc.set_pos(self.col - d // 2 + arc(r, dy), (self.slot - d) // 2)
        self.icons[i].set_scale(256 if middle else 256 * (self.small_d * 3 // 5) // self.ICON)
        disc.set_style_opa(255 - 200 * dy // r, 0)

    def selected_changed(self, i):
        if i >= 0 and hasattr(self, "name"):
            self.name.set_text(self.apps[i][1])
            self.tab.set_text(self.apps[i][2])
