# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How far along something is, or how loud: a progress bar and two level meters.

`Progress` fills from the left as work gets done, with an optional line of
text over it ("12 of 40", "3:05"). `Level` is a meter for sound: green, then
amber, then red near the top, with a peak mark that holds and then falls,
for a VU meter, a channel strip or a microphone check. `Segments` is the same
scale as a column (or row) of lit segments, the way a hardware output meter
looks::

    from applibs.ui.level import Level, Progress, Segments

    bar = Progress(col, 200, 12)
    bar.set(0.4, "4 of 10")

    vu = Level(col, 16, 120, vertical=True)
    vu.set(peak / 32768)            # every block of audio

    out = Segments(col, 12, 120, count=10)
    out.set(peak / 32768)
"""

import lvgl as lv
from . import look as ui

AMBER = 0.7  # where a level turns amber, as a share of the full scale
RED = 0.9  # and red
HOLD_MS = 800  # how long the peak mark holds before it falls
FALL = 0.04  # how far the level falls each update, as a share of the scale


class Progress:
    """A bar on *parent*, *w* by *h*, from 0.0 (empty) to 1.0 (full).

    With *symmetric*, negative and positive fractions fill from the center.
    """

    def __init__(self, parent, w, h=10, color=None, symmetric=False):
        bar = lv.bar(parent)
        bar.set_size(w, h)
        self.symmetric = symmetric
        if symmetric:
            bar.set_mode(lv.bar.MODE.SYMMETRICAL)
        bar.set_range(-1000 if symmetric else 0, 1000)
        bar.set_value(0, False)
        bar.set_style_bg_color(ui.KEY, lv.PART.MAIN)
        bar.set_style_bg_color(ui.ACCENT if color is None else color, lv.PART.INDICATOR)
        bar.set_style_radius(h // 2, lv.PART.MAIN)
        bar.set_style_radius(h // 2, lv.PART.INDICATOR)
        self.bar = bar
        self.label = None
        self.value = 0.0

    def set(self, fraction, text=None):
        """Fill to *fraction* and show optional *text* beside the bar."""
        fraction = max(-1.0 if self.symmetric else 0.0, min(1.0, fraction))
        self.value = fraction
        self.bar.set_value(int(fraction * 1000), False)
        if text is not None:
            if self.label is None:
                self.label = ui.label(self.bar.get_parent(), "", ui.tiny, ui.MUTED)
                self.label.align_to(self.bar, lv.ALIGN.OUT_BOTTOM_RIGHT, 0, 2)
            self.label.set_text(text)
            self.label.align_to(self.bar, lv.ALIGN.OUT_BOTTOM_RIGHT, 0, 2)


def zone_color(fraction):
    """The colour of a level at *fraction* of the full scale: green, amber or red."""
    return ui.BAD if fraction >= RED else (ui.WARN if fraction >= AMBER else ui.GOOD)


class Level:
    """A level meter on *parent*, *w* by *h*, filling up (*vertical*) or to the right.

    ``set(level)`` takes 0.0 to 1.0, as often as audio comes. The bar jumps
    up at once and falls back gently, the way a meter's needle does, and a
    thin mark holds the peak for `HOLD_MS` before it falls too. ``set_db``
    takes decibels below full scale instead.
    """

    def __init__(self, parent, w, h, vertical=False, floor_db=-48):
        self.vertical = vertical
        self.floor_db = floor_db
        base = lv.obj(parent)
        ui.plain(base)
        base.set_size(w, h)
        base.set_style_bg_color(ui.KEY, 0)
        base.set_style_bg_opa(lv.OPA.COVER, 0)
        base.set_style_radius(2, 0)
        self.base = base
        self.size = h if vertical else w
        fill = lv.obj(base)
        ui.plain(fill)
        fill.set_style_bg_opa(lv.OPA.COVER, 0)
        fill.set_style_radius(2, 0)
        self.fill = fill
        peak = lv.obj(base)
        ui.plain(peak)
        peak.set_style_bg_color(ui.WHITE, 0)
        peak.set_style_bg_opa(lv.OPA.COVER, 0)
        if vertical:
            peak.set_size(w, 2)
        else:
            peak.set_size(2, h)
        self.mark = peak
        self.w, self.h = w, h
        self.level = 0.0
        self.peak = 0.0
        self.held = 0
        self._drawn = (-1, -1)
        self._draw()

    def set(self, level):
        """Show *level*, 0.0 to 1.0 of the full scale."""
        level = 0.0 if level < 0 else (1.0 if level > 1 else level)
        self.level = level if level >= self.level else max(level, self.level - FALL)
        if level >= self.peak:
            self.peak = level
            self.held = lv.tick_get()
        elif lv.tick_elaps(self.held) > HOLD_MS:
            self.peak = max(self.level, self.peak - FALL)
        self._draw()

    def set_db(self, db):
        """Show *db* decibels below full scale (0 is full; `floor_db` and below is empty)."""
        self.set(0.0 if db <= self.floor_db else 1.0 - db / self.floor_db)

    def _draw(self):
        n = int(self.level * self.size + 0.5)
        p = int(self.peak * self.size + 0.5)
        if (n, p) == self._drawn:
            return
        self._drawn = (n, p)
        self.fill.set_style_bg_color(zone_color(self.level), 0)
        if self.vertical:
            self.fill.set_size(self.w, n)
            self.fill.set_pos(0, self.h - n)
            self.mark.set_pos(0, max(0, self.h - p - 1))
        else:
            self.fill.set_size(n, self.h)
            self.fill.set_pos(0, 0)
            self.mark.set_pos(min(self.w - 2, p), 0)
        if p > 0:
            self.mark.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.mark.add_flag(lv.obj.FLAG.HIDDEN)

    def lit(self):
        """How many pixels the bar fills now: for a check."""
        return self._drawn[0]


class Segments:
    """A meter of *count* lit segments on *parent*, *w* by *h*, filling up (*vertical*) or to the right.

    The bottom segments light green, the top ones amber and red, on the same
    scale as `Level`. ``set(level)`` takes 0.0 to 1.0 and repaints only the
    segments that change, so a meter updated every tick costs a few small
    rectangles. *colors* is (green, amber, red, unlit), look's own by default.
    *legend* puts a caption over the segments.
    """

    GAP = 2  # between segments, in pixels
    LEGEND_H = 16

    def __init__(self, parent, w, h, count=16, vertical=True, colors=None, legend="", legend_color=None):
        green, amber, red, off = colors if colors is not None else (ui.GOOD, ui.WARN, ui.BAD, ui.KEY)
        self._off = off
        self.count = count
        self.level = 0.0
        self._lit = 0
        base = ui.plain(lv.obj(parent))
        base.set_size(w, h)
        self.base = base
        top = 0
        if legend:
            top = self.LEGEND_H
            text = ui.label(base, legend.upper(), ui.tiny, ui.MUTED if legend_color is None else legend_color)
            text.set_width(w)
            text.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            text.set_pos(0, 0)
        span = (h - top) if vertical else w
        size = (span - self.GAP * (count - 1)) / count
        self._segments = []
        for i in range(count):
            seg = ui.plain(lv.obj(base))
            if vertical:
                seg.set_pos(0, int(top + span - (i + 1) * size - i * self.GAP))
                seg.set_size(w, int(size))
            else:
                seg.set_pos(int(i * (size + self.GAP)), top)
                seg.set_size(int(size), h - top)
            seg.set_style_radius(2, 0)
            seg.set_style_bg_opa(lv.OPA.COVER, 0)
            seg.set_style_bg_color(off, 0)
            fraction = (i + 1) / count
            self._segments.append((seg, red if fraction > RED else (amber if fraction > AMBER else green)))

    def set(self, level):
        """Light the segments that *level*, 0.0 to 1.0 of the full scale, covers."""
        level = 0.0 if level < 0 else (1.0 if level > 1 else float(level))
        self.level = level
        lit = int(level * self.count + 0.5)
        if lit == self._lit:
            return
        low, high = (self._lit, lit) if lit > self._lit else (lit, self._lit)
        for i in range(low, high):
            seg, color = self._segments[i]
            seg.set_style_bg_color(color if i < lit else self._off, 0)
        self._lit = lit

    def lit(self):
        """How many segments are lit now: for a check."""
        return self._lit
