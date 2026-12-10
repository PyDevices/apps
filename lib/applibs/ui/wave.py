# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw a block of audio as a waveform: one line, a column per pixel.

Each pixel column spans the lowest and highest sample that falls in it, so
a block of any length fills the width, and silence is a flat line through
the middle::

    from applibs.ui.wave import Waveform

    wave = Waveform(col, 240, 60)
    wave.set(samples)               # 16-bit samples: an array, a list or a memoryview

It's one LVGL line, redrawn only when a column moves.
"""

import struct

import lvgl as lv
from . import look as ui

# A line's points are whole numbers or floats, as LVGL was built.
_probe = lv.point_precise_t()
_probe.x = 1.5
_POINT = "<ff" if _probe.x == 1.5 else "<ii"
del _probe


class Waveform:
    """A waveform on *parent*, *w* by *h*, of samples from -*full* to *full*."""

    def __init__(self, parent, w, h, color=None, full=32768):
        self.w, self.h = w, h
        self.full = full
        base = lv.obj(parent)
        ui.plain(base)
        base.set_size(w, h)
        self.base = base
        line = lv.line(base)
        line.remove_flag(lv.obj.FLAG.CLICKABLE)
        line.set_style_line_width(1, 0)
        line.set_style_line_color(ui.ACCENT if color is None else color, 0)
        self.line = line
        self.columns = None
        self._points = b""  # LVGL keeps a pointer to these: they live as long as the line
        self.set(())

    def set(self, samples):
        """Draw *samples*; an empty block draws silence."""
        w, h = self.w, self.h
        mid = (h - 1) / 2
        scale = mid / self.full
        n = len(samples)
        cols = []
        for x in range(w):
            a = x * n // w
            b = max(a + 1, (x + 1) * n // w)
            if n:
                lo = hi = samples[a]
                for i in range(a + 1, min(b, n)):
                    s = samples[i]
                    if s < lo:
                        lo = s
                    elif s > hi:
                        hi = s
                top = int(mid - hi * scale + 0.5)
                bottom = int(mid - lo * scale + 0.5)
            else:
                top = bottom = int(mid + 0.5)
            cols.append((max(0, top), min(h - 1, bottom)))
        if cols == self.columns:
            return
        self.columns = cols
        points = bytearray()
        for x, (top, bottom) in enumerate(cols):
            # Down one column and up the next, so one line draws them all.
            if x & 1:
                points += struct.pack(_POINT, x, bottom) + struct.pack(_POINT, x, top)
            else:
                points += struct.pack(_POINT, x, top) + struct.pack(_POINT, x, bottom)
        self._points = points
        self.line.set_points(points, 2 * len(cols))
