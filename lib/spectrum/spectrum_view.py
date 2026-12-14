# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""
spectrum_view.py -- draws a log-frequency spectrum analyzer with pygraphics.

``SpectrumView`` keeps no frame of its own. Each bar is drawn from a few
columns one bar wide that every bar shares: the background under a bar, the
same with the bar fully lit, and the bar's gradient. Each frame sends only the
rows of each bar that moved, straight from those columns to the panel, and a
bar that a grid line crosses has the line drawn in on the way. The rest of the
background (the grid between the bars, the labels) is painted a strip at a
time when the meter starts and after something has covered it. At 480 x 164
the view holds about 33 KB.

A bar is one run of a precomputed column, so its cost does not grow with its
height. The reflection under the baseline is a shorter column, and the gaps
of the segmented style are a colour key in the bar column, so the grid shows
through them.

Levels come in as 0..1 per band (0 = the floor, 1 = full scale); the view
applies the rise and fall ballistics and the peak-hold caps itself, so a
source only has to say how loud each band is right now.
"""

import math

from pygraphics import RGB565, Font, FrameBuffer

# Bottom-to-top colour stops of the bars: deep blue, blue, cyan, teal, violet.
PALETTE = (
    (0.00, (10, 24, 110)),
    (0.28, (0, 84, 220)),
    (0.52, (0, 180, 245)),
    (0.70, (30, 240, 225)),
    (0.86, (120, 150, 255)),
    (1.00, (200, 110, 255)),
)
BG_TOP = (1, 3, 10)  # background at the top of the plot
BG_BASE = (4, 10, 26)  # background at the baseline
BG_FLOOR = (2, 5, 14)  # under the baseline (reflection and labels)
GRID = (20, 36, 64)
GRID_MINOR = (13, 24, 46)
BASELINE = (30, 70, 120)
LABEL = (96, 136, 180)
LABEL_DECADE = (150, 205, 240)

# 35 Hz, not 20: on the P4 with a full-range track the 22, 26 and 30 Hz bars
# sat near empty and every bar from 35 Hz up moved (the default for `audioanalysis.Meter`).
LOW_HZ = 35.0
HIGH_HZ = 20000.0
LABELS = (50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000)

ATTACK_S = 0.025  # rise time constant
FALL_PER_S = 1.6  # bars fall this much of full scale per second
PEAK_HOLD_S = 0.55  # peak caps hang this long before falling
PEAK_GRAVITY = 2.6  # then accelerate down at this (full scale per s^2)

KEY = 0x0020  # colour key for transparent gradient rows; never a drawn colour


def rgb565(rgb):
    r, g, b = rgb
    c = ((int(r) & 0xF8) << 8) | ((int(g) & 0xFC) << 3) | (int(b) >> 3)
    return c + 1 if c == KEY else c


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def palette_at(frac):
    if frac <= PALETTE[0][0]:
        return PALETTE[0][1]
    for i in range(1, len(PALETTE)):
        f1, c1 = PALETTE[i]
        if frac <= f1:
            f0, c0 = PALETTE[i - 1]
            return mix(c0, c1, (frac - f0) / (f1 - f0))
    return PALETTE[-1][1]


def band_count_for(plot_w):
    """About one band per 12-16 px, clamped to 16..48."""
    return max(16, min(48, plot_w // (12 if plot_w < 480 else 16)))


def label_text(hz):
    return "{}k".format(hz // 1000) if hz >= 1000 else str(hz)


def band_centres(n):
    """Centre frequency of each of ``n`` log-spaced bands between LOW_HZ and HIGH_HZ."""
    span = HIGH_HZ / LOW_HZ
    return [LOW_HZ * span ** ((i + 0.5) / n) for i in range(n)]


class SpectrumView:
    def __init__(self, width, height, bands=None, style="smooth"):
        self.width = width
        self.height = height
        self.style = style

        # Layout, all from the screen size.
        big = height >= 300
        self.font = Font(height=16 if big else 8)
        fh = self.font.height
        pad = max(3, min(width, height) // 40)
        side = max(pad, (3 * 8) // 2 + 2)  # room for a centred "20k" at the right edge
        plot_w = width - 2 * side
        n = bands or band_count_for(plot_w)
        pitch = plot_w // n
        self.bands = n
        self.pitch = pitch
        self.gap = max(1, pitch // 5)
        self.bar_w = pitch - self.gap
        self.x0 = side + (plot_w - n * pitch) // 2 + self.gap // 2
        self.span_x0 = self.x0 - self.gap // 2  # left edge of the band span
        self.span_w = n * pitch
        self.label_y = height - fh - max(2, pad // 2)
        free = self.label_y - pad - 3
        self.refl_h = max(4, free // 8)
        self.top = pad
        self.baseline = self.label_y - 3 - self.refl_h - 1  # first row below the bars
        self.plot_h = self.baseline - self.top
        self.refl_y = self.baseline + 1
        self.cap_h = max(2, self.plot_h // 120 + 1)
        self.hi_h = max(1, self.plot_h // 180)
        seg_pitch = max(4, self.plot_h // 44)
        self.seg_pitch = seg_pitch if style == "segmented" else 0

        self._build_columns()

        # Ballistics state: bar level, peak level, peak hold timer, peak velocity.
        self.level = [0.0] * n
        self.peak = [0.0] * n
        self.hold = [0.0] * n
        self.pvel = [0.0] * n
        # What the panel shows of each bar: its height, its cap's row and
        # its reflection's height. Nothing, until the bars are drawn.
        self._shown_h = [0] * n
        self._shown_cap = [-1] * n
        self._shown_rr = [0] * n

    # --- static art -------------------------------------------------------

    def _bg_row_color(self, y):
        if y >= self.baseline:
            return BG_FLOOR
        t = (y - self.top) / max(1, self.plot_h)
        t = max(0.0, min(1.0, t))
        return mix(BG_TOP, BG_BASE, t * t)

    def _paint_background(self, fb, ox, oy, rows, grid=True):
        """Paint the background's rows *oy* to *oy* + *rows* into *fb*, shifted
        left by *ox*: a strip of the whole meter, or one bar's column. With
        *grid* False the vertical grid lines are left out."""
        w = self.width
        # Vertical gradient, one hline per row.
        for y in range(max(0, oy), min(self.height, oy + rows)):
            fb.hline(-ox, y - oy, w, rgb565(self._bg_row_color(y)))
        x0, x1 = self.span_x0 - ox, self.span_x0 + self.span_w - ox
        # Horizontal grid: quarters of full scale.
        for q in (1, 2, 3):
            y = self.baseline - (self.plot_h * q) // 4
            fb.hline(x0, y - oy, x1 - x0, rgb565(GRID_MINOR if q != 2 else GRID))
        fb.hline(x0, self.top - oy, x1 - x0, rgb565(GRID_MINOR))
        # Vertical grid and labels at the true log position of each frequency.
        fh = self.font.height
        for hz in LABELS:
            x = self.freq_x(hz)
            decade = hz in (100, 1000, 10000)
            if grid and x < x1 + ox - 1:
                fb.vline(x - ox, self.top - oy, self.plot_h, rgb565(GRID if decade else GRID_MINOR))
            s = label_text(hz)
            tw = self.font.text_width(s)
            tx = max(0, min(self.width - tw, x - tw // 2))
            self.font.text(fb, s, tx - ox, self.label_y - oy, rgb565(LABEL_DECADE if decade else LABEL))
            fb.vline(x - ox, self.label_y - 3 - oy, 2, rgb565(LABEL))
        if fh >= 16:
            self.font.text(fb, "Hz", 2 - ox, self.label_y - oy, rgb565(LABEL))
        fb.hline(x0, self.baseline - oy, x1 - x0, rgb565(BASELINE))

    def freq_x(self, hz):
        u = math.log(hz / LOW_HZ) / math.log(HIGH_HZ / LOW_HZ)
        return self.span_x0 + int(u * self.span_w + 0.5)

    def _build_columns(self):
        """The columns every bar is drawn from, each one bar wide and as tall
        as the plot and the reflection under it: the background, the same
        with a bar fully lit, and the bar's own gradient. Every bar shares
        them; a bar that a vertical grid line crosses has the line drawn in
        on the way to the panel. A frame sends row runs of these straight to
        the panel, so the meter holds a few columns rather than whole frames,
        and a 2 MB-PSRAM board has room for it."""
        bw, ph, rh, top = self.bar_w, self.plot_h, self.refl_h, self.top
        ch = self._ch = self.refl_y + rh - top  # column height in rows
        sp = self.seg_pitch
        # Bar column: row 0 is the top of the plot.
        col = bytearray(bw * ph * 2)
        cfb = FrameBuffer(col, bw, ph, RGB565)
        self._hilite = [0] * ph
        self._capcol = [0] * ph
        for r in range(ph):
            h = ph - r  # height of this row above the baseline, 1..ph
            c = palette_at(h / ph)
            gap = sp and (h % sp == 0)
            cfb.hline(0, r, bw, KEY if gap else rgb565(c))
            self._hilite[r] = rgb565(mix(c, (255, 255, 255), 0.45))
            self._capcol[r] = rgb565(mix(c, (235, 240, 255), 0.7))
        self._col = col
        # Reflection column: row 0 sits just under the baseline and mirrors the
        # bar's bottom row; it fades into the floor and skips every other line.
        rcol = bytearray(bw * rh * 2)
        rfb = FrameBuffer(rcol, bw, rh, RGB565)
        for i in range(rh):
            h = i + 1
            c = palette_at(h / ph)
            fade = 0.75 * (1 - i / rh) ** 1.2
            gap = (i & 1) or (sp and (h % sp == 0))
            rfb.hline(0, i, bw, KEY if gap else rgb565(mix(BG_FLOOR, c, fade)))

        bg = bytearray(bw * ch * 2)
        self._paint_background(FrameBuffer(bg, bw, ch, RGB565), self.x0, top, ch, grid=False)
        lit = bytearray(bg)
        lfb = FrameBuffer(lit, bw, ch, RGB565)
        lfb.blit((col, bw, ph, RGB565), 0, 0, KEY)
        lfb.blit((rcol, bw, rh, RGB565), 0, self.refl_y - top, KEY)
        self._cbg = memoryview(bg)
        self._clit = memoryview(lit)

        # The vertical grid lines inside each bar: (column, colour) pairs.
        lines = [None] * self.bands
        right = self.span_x0 + self.span_w - 1
        for hz in LABELS:
            x = self.freq_x(hz)
            if x >= right:
                continue
            i = (x - self.x0) // self.pitch
            dx = x - self.x0 - i * self.pitch
            if 0 <= i < self.bands and dx < bw:
                c = rgb565(GRID if hz in (100, 1000, 10000) else GRID_MINOR)
                lines[i] = (lines[i] or ()) + ((dx, c),)
        self._lines = lines

        # Where a crossed bar's rows, the highlight and the cap are made up
        # on their way to the panel; also the strip the background is
        # painted through.
        scratch = bytearray(max(bw * ch, self.width * 8) * 2)
        self._scratch = memoryview(scratch)
        self._sfb = FrameBuffer(scratch, bw, ch, RGB565)
        self._strip_rows = len(scratch) // (self.width * 2)
        self._hi = bytearray(bw * self.hi_h * 2)
        self._hifb = FrameBuffer(self._hi, bw, self.hi_h, RGB565)
        self._cap = bytearray(bw * self.cap_h * 2)
        self._capfb = FrameBuffer(self._cap, bw, self.cap_h, RGB565)

    # --- per frame ----------------------------------------------------------

    def update(self, targets, dt):
        """Move the bars toward ``targets`` (0..1 per band) over ``dt`` seconds."""
        a = 1 - math.exp(-dt / ATTACK_S)
        fall = FALL_PER_S * dt
        level, peak, hold, pvel = self.level, self.peak, self.hold, self.pvel
        for i in range(self.bands):
            t = targets[i]
            t = 0.0 if t < 0 else (1.0 if t > 1 else t)
            v = level[i]
            if t > v:
                v += (t - v) * a
            else:
                v = max(t, v - fall)
            level[i] = v
            if v >= peak[i]:
                peak[i] = v
                hold[i] = PEAK_HOLD_S
                pvel[i] = 0.0
            elif hold[i] > 0:
                hold[i] -= dt
            else:
                pvel[i] += PEAK_GRAVITY * dt
                peak[i] = max(v, peak[i] - pvel[i] * dt)

    def _rows(self, i, r0, r1, lit):
        """Bar *i*'s column rows *r0* to *r1*, lit or not, with the grid
        line that crosses it, if one does."""
        bw2 = self.bar_w * 2
        lines = self._lines[i]
        if lines is None or r0 >= self.plot_h:
            return (self._clit if lit else self._cbg)[r0 * bw2 : r1 * bw2]
        n = r1 - r0
        s = self._scratch
        s[: n * bw2] = self._cbg[r0 * bw2 : r1 * bw2]
        fb = self._sfb
        for dx, c in lines:
            fb.vline(dx, 0, min(r1, self.plot_h) - r0, c)
        if lit:
            fb.blit((memoryview(self._col)[r0 * bw2 :], self.bar_w, min(r1, self.plot_h) - r0, RGB565), 0, 0, KEY)
        return s[: n * bw2]

    def render_columns(self, blit):
        """Draw this frame bar by bar, calling ``blit(buf, x, y, w, h)`` for
        each run of rows that changed. Only what moved is sent, and *blit*
        must be done with *buf* when it returns: the buffer is used again."""
        ph, bw, top = self.plot_h, self.bar_w, self.top
        bw2 = bw * 2
        cap_h, hi_h = self.cap_h, self.hi_h
        sp = self.seg_pitch
        roff = self.refl_y - top
        rh = self.refl_h
        hilite, capcol = self._hilite, self._capcol
        shown_h, shown_cap, shown_rr = self._shown_h, self._shown_cap, self._shown_rr
        level, peak = self.level, self.peak
        rows = self._rows
        x = self.x0
        pitch = self.pitch
        for i in range(self.bands):
            h = int(level[i] * ph)
            if sp:
                h -= h % sp
            p = int(peak[i] * ph)
            cy = ph - p - cap_h - 1 if p > 0 else -1  # cap row in column coords
            oh, ocy = shown_h[i], shown_cap[i]
            if h != oh or cy != ocy:
                bt, obt = ph - h, ph - oh
                r0 = bt if bt < obt else obt
                if 0 <= cy < r0:
                    r0 = cy
                if 0 <= ocy < r0:
                    r0 = ocy
                r1 = (bt if bt > obt else obt) + (0 if sp else hi_h)
                if ocy >= 0 and ocy + cap_h > r1:
                    r1 = ocy + cap_h
                if r1 > ph:
                    r1 = ph
                if r0 < bt:
                    blit(rows(i, r0, bt, False), x, top + r0, bw, bt - r0)
                if bt < r1:
                    blit(rows(i, bt, r1, True), x, top + bt, bw, r1 - bt)
                if h > 0 and not sp:
                    hh = hi_h if hi_h < h else h
                    self._hifb.fill(hilite[bt])
                    blit(self._hi if hh == hi_h else memoryview(self._hi)[: bw2 * hh], x, top + bt, bw, hh)
                if cy >= 0:
                    self._capfb.fill(capcol[ph - p])
                    blit(self._cap, x, top + cy, bw, cap_h)
                shown_h[i] = h
                shown_cap[i] = cy
            rr = h if h < rh else rh
            orr = shown_rr[i]
            if rr != orr:
                if rr > orr:
                    blit(self._clit[(roff + orr) * bw2 : (roff + rr) * bw2], x, top + roff + orr, bw, rr - orr)
                else:
                    blit(self._cbg[(roff + rr) * bw2 : (roff + orr) * bw2], x, top + roff + rr, bw, orr - rr)
                shown_rr[i] = rr
            x += pitch

    def paint(self, blit):
        """Paint the whole meter through ``blit(buf, x, y, w, h)``: the
        background a strip at a time, then the bars as they are now. For the
        first frame, and after something else drew over the meter."""
        w, rows, s = self.width, self._strip_rows, self._scratch
        for y in range(0, self.height, rows):
            n = min(rows, self.height - y)
            buf = s[: w * n * 2]  # every row is painted from edge to edge
            self._paint_background(FrameBuffer(buf, w, n, RGB565), 0, y, n)
            blit(buf, 0, y, w, n)
        n = self.bands
        self._shown_h, self._shown_cap, self._shown_rr = [0] * n, [-1] * n, [0] * n
        self.render_columns(blit)

    def compose(self):
        """The whole frame as the panel shows it, for a screenshot: a new
        buffer the size of the meter."""
        frame = bytearray(self.width * self.height * 2)
        fb = FrameBuffer(frame, self.width, self.height, RGB565)
        h, c, r = self._shown_h, self._shown_cap, self._shown_rr
        lv, pk = self.level, self.peak
        ph = self.plot_h
        # Draw the bars as last shown, not as their levels have moved since.
        self.level = [(x + 0.5) / ph for x in h]
        self.peak = [(ph - y - self.cap_h - 1 + 0.5) / ph if y >= 0 else 0 for y in c]
        try:
            self.paint(fb.blit_rect)
        finally:
            self.level, self.peak = lv, pk
            self._shown_h, self._shown_cap, self._shown_rr = h, c, r
        return frame
