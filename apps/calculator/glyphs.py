# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Key faces drawn from markup: the signs a font may not have, and small type.

A key's label is plain text with a few marks:

    ``^{..}``   raised text, as in ``x^{2}``
    ``_{..}``   lowered text, as in ``log_{y}x``
    ``{times}`` ``{div}`` ``{rad}`` ``{cbrt}`` ``{pi}``   a sign drawn with lines

The multiplication and division signs, the square and cube root and pi are
drawn here with LVGL lines and dots, so they look the same on every font and
every interpreter. A root sign draws its bar over the text that follows it.
"""

import lvgl as lv

from applibs.ui import look as ui

SIGNS = ("times", "div", "rad", "cbrt", "pi")
#: What each sign reads as where only text will do (a log, a test, a font with no glyphs).
PLAIN = {"times": "x", "div": "/", "rad": "sqrt", "cbrt": "cbrt", "pi": "pi"}


def parse(markup):
    """Split *markup* into ``(kind, text)`` parts.

    *kind* is ``"t"`` for text, ``"sup"`` for raised text, ``"sub"`` for lowered
    text and ``"g"`` for a sign, whose text is its name.
    """
    parts = []
    run = ""
    i = 0
    n = len(markup)
    while i < n:
        ch = markup[i]
        if ch in "^_" and markup[i + 1:i + 2] == "{":
            end = markup.index("}", i)
            if run:
                parts.append(("t", run))
                run = ""
            parts.append(("sup" if ch == "^" else "sub", markup[i + 2:end]))
            i = end + 1
        elif ch == "{":
            end = markup.index("}", i)
            if markup[i + 1:end] not in SIGNS:
                raise ValueError("no sign named %r" % markup[i + 1:end])
            if run:
                parts.append(("t", run))
                run = ""
            parts.append(("g", markup[i + 1:end]))
            i = end + 1
        else:
            run += ch
            i += 1
    if run:
        parts.append(("t", run))
    return parts


def plain(markup):
    """*markup* as text alone: ``x^{2}`` is ``x^2`` and ``{rad}x`` is ``sqrt x``."""
    out = ""
    for kind, text in parse(markup):
        if kind == "t":
            out += text
        elif kind == "sup":
            out += "^" + text
        elif kind == "sub":
            out += "_" + text
        else:
            out += PLAIN[text] + (" " if text in ("rad", "cbrt") else "")
    return out.strip()


def smaller(font, fonts):
    """The font after *font* in *fonts* (largest first), or *font* at the end."""
    for i, f in enumerate(fonts):
        if f is font and i + 1 < len(fonts):
            return fonts[i + 1]
    return font


def _text(box, text, font, color, x, y):
    lbl = ui.label(box, text, font, color)
    lbl.set_pos(x, y)
    lbl.update_layout()
    return lbl, lbl.get_width()


def _width(box, text, font):
    lbl = ui.label(box, text, font)
    lbl.set_pos(-10000, -10000)
    lbl.update_layout()
    width = lbl.get_width()
    lbl.delete()
    return width


def _line(box, points, thick, color, keep):
    """A line through *points* (``(x, y)`` pixels) drawn into *box*."""
    pts = []
    for x, y in points:
        p = lv.point_precise_t()
        p.x = x
        p.y = y
        pts.append(p)
    keep.append(pts)  # LVGL reads the points while it draws: they must outlive this call
    line = lv.line(box)
    line.set_points(pts, len(pts))
    line.set_style_line_width(thick, 0)
    line.set_style_line_color(color, 0)
    line.set_style_line_rounded(True, 0)
    line.set_pos(0, 0)
    return line


def _dot(box, x, y, size, color):
    d = ui.plain(lv.obj(box))
    d.set_size(size, size)
    d.set_pos(x, y)
    d.set_style_radius(lv.RADIUS_CIRCLE, 0)
    d.set_style_bg_color(color, 0)
    d.set_style_bg_opa(lv.OPA.COVER, 0)
    return d


def _sign(box, name, x, top, lh, thick, color, keep, after, small):
    """Draw the sign *name* with its left edge at *x*; return its width.

    *top* is where the line of text starts, *lh* its height, *after* the width
    of the text a root sign goes over.
    """
    if name == "times":
        s = lh * 55 // 100
        y = top + lh * 56 // 100 - s // 2
        _line(box, ((x + 2, y), (x + 2 + s, y + s)), thick, color, keep)
        _line(box, ((x + 2 + s, y), (x + 2, y + s)), thick, color, keep)
        return s + 4
    if name == "div":
        s = lh * 62 // 100
        mid = top + lh * 56 // 100
        _line(box, ((x + 2, mid), (x + 2 + s, mid)), thick, color, keep)
        d = max(2, thick + 1)
        gap = max(3, lh // 5)
        _dot(box, x + 2 + s // 2 - d // 2, mid - gap - d // 2, d, color)
        _dot(box, x + 2 + s // 2 - d // 2, mid + gap - d // 2, d, color)
        return s + 4
    if name == "pi":
        w = lh * 62 // 100
        y0 = top + lh * 32 // 100
        y1 = top + lh * 80 // 100
        _line(box, ((x + 1, y0), (x + w, y0)), thick, color, keep)
        _line(box, ((x + w * 3 // 10, y0), (x + w * 24 // 100, y1)), thick, color, keep)
        _line(box, ((x + w * 72 // 100, y0), (x + w * 70 // 100, y1 - 2), (x + w * 78 // 100, y1)), thick, color, keep)
        return w + 3
    # A root: a short tick, a stroke down, a stroke up, then the bar over what follows.
    lead = 0
    if name == "cbrt":
        lbl, lead = _text(box, "3", small, color, x, top + lh * 6 // 100)
        lead = max(lead - 1, 0)
    bar = top + lh * 18 // 100
    foot = top + lh * 88 // 100
    hx = x + lead
    step = lh * 36 // 100
    _line(box, ((hx, top + lh * 62 // 100), (hx + step // 4, top + lh * 56 // 100),
                (hx + step // 2 + 1, foot), (hx + step, bar), (hx + step + after + 4, bar)),
          thick, color, keep)
    return lead + step + 2


def draw(parent, markup, font, color, fonts, keep):
    """Draw *markup* in *font* into a new box in *parent*; return ``(box, w, h)``.

    *fonts* are the fonts to take small type from, largest first. *keep* is a
    list the drawing's line points are put in: hold on to it as long as the box.
    """
    parts = parse(markup)
    lh = font.line_height
    small = smaller(font, fonts)
    sh = small.line_height
    up = any(kind == "sup" for kind, _ in parts)
    down = any(kind == "sub" for kind, _ in parts)
    top = lh * 22 // 100 if up else 0
    bottom = lh * 22 // 100 if down else 0
    box = ui.plain(lv.obj(parent))
    box.remove_flag(lv.obj.FLAG.CLICKABLE)
    thick = max(1, lh // 10)
    x = 0
    for i, (kind, text) in enumerate(parts):
        if kind == "t":
            _, w = _text(box, text, font, color, x, top)
        elif kind == "sup":
            _, w = _text(box, text, small, color, x, 0)
        elif kind == "sub":
            _, w = _text(box, text, small, color, x, top + lh * 30 // 100)
        else:
            after = 0
            if text in ("rad", "cbrt") and i + 1 < len(parts) and parts[i + 1][0] == "t":
                after = _width(box, parts[i + 1][1], font)
            w = _sign(box, text, x, top, lh, thick, color, keep, after, small)
        x += w
    h = top + lh + bottom
    box.set_size(max(x, 1), h)
    return box, x, h


def fit(parent, markup, fonts, color, max_w, max_h, keep):
    """Draw *markup* in the first of *fonts* (largest first) that fits *max_w* by *max_h*.

    The smallest font is used if none fits. Returns ``(box, w, h)``.
    """
    for i, font in enumerate(fonts):
        keep[:] = []
        box, w, h = draw(parent, markup, font, color, fonts, keep)
        if (w <= max_w and h <= max_h) or i == len(fonts) - 1:
            return box, w, h
        box.delete()
