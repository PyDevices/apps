# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A player's now-playing screen: the cover, the track, the transport and the volume.

`Layout` says where everything goes for an app area of a given size, and
`NowPlaying` builds it: the cover with a glow in its own colour, the line
naming where the sound comes from, the track's lines, a progress line with
the two times, round transport buttons, a volume slider, and twelve tall
spectrum bars under the cover that take their room from it while there's
audio to show. It builds every widget once and then only changes them. A
player app subclasses it to add what's its own: Bluetooth Receiver's
pairing and calls, Spotify's speaker.

Its controls draw with `applibs.ui.controls.glyphs`. Import this module as
``applibs.media.nowplaying``.
"""

import lvgl as lv

from applibs.ui.controls import fonts, glyphs
from applibs.ui.controls.bars import SpectrumBars
from applibs.ui.controls.ring_button import RingButton
from applibs.ui.controls.theme import BLACK
from applibs.ui.theme import DARK

BG = DARK["BG"]
TEXT = 0xFFFFFF
SUB = 0xC6CDD8  # the artist: a step down from the title
MUTED = 0x7D8799  # the album, the details and the times
LINE = 0x3A4458  # the thin outlines
TEAL = 0x4DB6AC  # the accent until a cover gives one


_sizes = []  # (built-in font, its size) for each font below


def _font(*sizes):
    """The built-in Montserrat of the first of *sizes* this firmware has, each one of `fonts.SIZES`."""
    for s in sizes:
        f = getattr(lv, "font_montserrat_%d" % s, None)
        if f is not None:
            _sizes.append((f, s))
            return f
    return lv.font_get_default()


# The built-in fonts, for measuring. A label made by `label` in one of them
# also draws the accented letters of Latin-1 (`applibs.ui.controls.fonts`), at the same
# line height.
F_HUGE = _font(40, 32, 24, 16, 14)
F_TITLE = _font(32, 24, 16, 14)
F_BIG = _font(24, 16)
F_MID = _font(16, 14)
F_BODY = _font(16, 14)
F_SMALL = _font(14)
F_TINY = _font(14)


def clock(ms):
    """``m:ss``, or ``h:mm:ss`` for an hour or more."""
    s = max(0, ms // 1000)
    if s >= 3600:
        return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)
    return "%d:%02d" % (s // 60, s % 60)


def mix(a, b, t):
    """``0xRRGGBB`` *t* of the way from *a* to *b*."""
    out = 0
    for shift in (16, 8, 0):
        x = (a >> shift) & 255
        y = (b >> shift) & 255
        out |= int(x + (y - x) * t + 0.5) << shift
    return out


def accent_of(pixels, w, h):
    """A colour for the screen from a cover's RGB565 *pixels*: its most vivid
    hue, made light enough to read on the dark background. A grey cover
    gives a soft white."""
    r = g = b = wt = 0.0
    step = max(1, w // 24)
    for y in range(step // 2, h, step):
        row = y * w
        for x in range(step // 2, w, step):
            i = (row + x) * 2
            v = pixels[i] | pixels[i + 1] << 8
            pr = (v >> 8) & 0xF8
            pg = (v >> 3) & 0xFC
            pb = (v << 3) & 0xF8
            hi = max(pr, pg, pb)
            if hi < 40:
                continue
            sat = (hi - min(pr, pg, pb)) / hi
            k = sat * sat * hi
            r += pr * k
            g += pg * k
            b += pb * k
            wt += k
    if wt < 200:
        return 0xDCE3EC
    r, g, b = r / wt, g / wt, b / wt
    hi = max(r, g, b)
    lo = min(r, g, b)
    # Keep the hue; set the saturation and brightness for text on BG.
    sat = (hi - lo) / hi if hi else 0
    sat = 0.38 if sat < 0.38 else (0.78 if sat > 0.78 else sat)
    val = 245.0
    out = 0
    for c in (r, g, b):
        f = (c - lo) / (hi - lo) if hi > lo else 1.0
        out = (out << 8) | int(val * (1 - sat * (1 - f)))
    return out


def plain(obj):
    """*obj* with LVGL's theme styles taken off: no scrolling, no clicks."""
    obj.remove_style_all()
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    obj.remove_flag(lv.obj.FLAG.CLICKABLE)
    return obj


def box(parent, x, y, w, h):
    """A plain `lv.obj` at *x*, *y* in *parent*, *w* x *h*."""
    o = plain(lv.obj(parent))
    o.set_pos(x, y)
    o.set_size(w, h)
    return o


def label(parent, font, rgb, space=0):
    """An empty label in *font* and colour *rgb*, its letters *space* apart.

    With one of the fonts above and its Latin-1 font installed, it draws
    accented letters too, as in Beyoncé.
    """
    lbl = lv.label(parent)
    lbl.set_text("")
    style_label(lbl, font, rgb, space)
    return lbl


def style_label(lbl, font, rgb, space=0):
    """Style a label with the player's font and its accented letters."""
    for f, s in _sizes:
        if f is font:
            try:
                fonts.use(lbl, s)
            except ImportError:
                lbl.set_style_text_font(font, 0)
            break
    else:
        lbl.set_style_text_font(font, 0)
    lbl.set_style_text_color(lv.color_hex(rgb), 0)
    if space:
        lbl.set_style_text_letter_space(space, 0)


def show(obj, on):
    """Show *obj*, or hide it."""
    if on:
        obj.remove_flag(lv.obj.FLAG.HIDDEN)
    else:
        obj.add_flag(lv.obj.FLAG.HIDDEN)


MODE_ICON = 24
MODE_HIT = 40  # each button's square, a finger's size around the icon
WIDE = (600, 360)  # an app area this big or bigger has the cover on the left, the rest in a column beside it
COLUMN = 360  # that column's width
SMALL = (400, 220)  # under this width or height, the smallest controls and fonts
ROUND_MARGIN = 6  # how far everything keeps in from a round screen's edge
CAP = 30  # the top of a round screen the compact status bar covers
MIN_COVER = 40  # a cover that would shrink under this keeps its room: no spectrum under it
SWITCH_ROOM = (250, 160)  # a setting's width at the top right of the app's area, and on a small one
# What each size of screen uses: the margin, the transport's small ring, play
# ring and gap, and the gap between the two rows of modes and volume.
METRICS = {
    "large": (24, 56, 72, 14, 44),
    "medium": (12, 44, 56, 12, 36),
    "small": (8, 36, 44, 10, 32),
}


class Layout:
    """Where everything goes in an app area *w* x *h* pixels.

    An area of 600 x 360 or more has the cover on the left and the rest in a
    column beside it. A smaller landscape area (480 x 320, 320 x 240) keeps
    the cover and the column, with the source's line along the top and the
    progress bar, the transport and the volume along the bottom. A square or
    round screen stacks everything in one column down the middle, and drops
    the cover, then the album and the details, when there's no room for them.

    *switch* is True when a setting (a labelled switch) sits in the app's
    area, not in the shell's header: room is kept for it at the top.
    *round_* keeps everything inside a round screen's circle.

    The spectrum takes its room from the cover: `small` is the cover made
    smaller and `bars` the band under it where the bars go: as wide as the
    smaller cover, or the cover's whole room when the cover is small.
    Both are None when the cover is too small to give up that room.
    """

    def __init__(self, w, h, switch=False, round_=False):
        self.w, self.h = w, h
        self.round = round_
        self.switch = switch
        small = w < SMALL[0] or h < SMALL[1]
        if w >= WIDE[0] and h >= WIDE[1]:
            self.kind, size = "wide", "large"
        elif w > h * 5 // 4 and not round_:
            self.kind, size = "side", "small" if small else "medium"
        else:
            self.kind, size = "stack", "small" if small else "medium"
        self.size = size
        m, ring, play, gap, rows = METRICS[size]
        self.m = m
        self.mode_rows = rows
        if size == "large":
            self.fonts = (F_TITLE, F_BIG, F_BODY, F_SMALL)  # title, artist, album, details
            self.title_lines = 2
        elif size == "medium":
            self.fonts = (F_BIG, F_BODY, F_SMALL, F_TINY)
            self.title_lines = 1
        else:
            self.fonts = (F_MID, F_SMALL, F_TINY, F_TINY)
            self.title_lines = 1
        self.ring, self.play, self.gap = ring, play, gap
        self.extras = True  # the album and the details
        self.eyebrow = True  # NOW PLAYING over the title
        self.center = False  # each line centred, not from the left
        self.switch_at = None  # where the setting goes when it's in the app's area
        self.bottom = h
        self.codec = True  # the stream's details between the two times
        self.times = True  # the two times under the progress bar
        getattr(self, "_" + self.kind)()
        self._split()
        if not hasattr(self, "modes"):
            # Shuffle over the volume's mark, repeat over the slider's end.
            vx, vw = self.volume[0], self.volume[1]
            margin = (MODE_HIT - MODE_ICON) // 2
            self.modes = (vx - margin, vx + vw - 8 - MODE_ICON - margin)

    def _split(self):
        # The cover, smaller and centred where it was, with the bars under
        # it. A small cover gives up a larger share, so the bars stay tall
        # enough to read, and they take the whole width of the room it had
        # rather than leave a gap either side of a narrow row.
        x, y, s = self.cover
        bh = max(24, s // 4, min(s * 2 // 5, 56))
        c = s - bh - (self.m // 2 + 4)
        if c >= MIN_COVER:
            cx = x + (s - c) // 2
            self.small = (cx, y, c)
            if c < s * 2 // 3:
                self.bars = (x, y + s - bh, s, bh)
            else:
                self.bars = (cx, y + s - bh, c, bh)
        else:
            self.small = self.bars = None

    def _text_need(self):
        """How tall the lines about the track are, with what's shown."""
        title, artist, album, meta = self.fonts
        need = self.title_lines * title.get_line_height() + artist.get_line_height() + 6
        if self.eyebrow:
            need += F_SMALL.get_line_height() + 6
        if self.extras:
            need += album.get_line_height() + meta.get_line_height() + 12
        return need

    def _rows(self, y):
        """The transport's row at *y*: where the volume sits alone, and the
        middles of the modes' row and the volume's row under it."""
        mid = y + self.play // 2
        half = self.mode_rows // 2
        return mid, mid - half, mid + half

    def _wide(self):
        w, h, m = self.w, self.h, self.m
        s = min(h - 2 * m, w - 3 * m - COLUMN)
        cy = (h - s) // 2
        self.cover = (m, cy, s)
        cx = m + s + m
        cw = w - m - cx
        self.source = (cx, max(cy, 44) if self.switch else cy, cw)
        ty = self.source[1] + 36
        trans_y = h - m - self.play + 6
        py = trans_y - 34
        self.text = (cx, ty, cw, py - 12 - ty)
        self.progress = (cx, py, cw)
        self.transport = (cx, trans_y)
        end = cx + 2 * self.ring + self.play + 2 * self.gap
        alone, over, under = self._rows(trans_y)
        self.volume = (end + 22, cx + cw - end - 22, alone, over, under)
        if self.switch:
            self.switch_at = ("right", 8)

    def _side(self):
        w, h, m = self.w, self.h, self.m
        strip = 34 if self.size == "medium" else 30
        # The source's line along the top, beside the setting.
        room = (SWITCH_ROOM[0] if self.size == "medium" else SWITCH_ROOM[1]) if self.switch else 0
        self.source = (m, 4 + strip // 2 - 9, w - 2 * m - room)
        top = 4 + strip + 2
        trans_y = h - m - self.play
        py = trans_y - (34 if self.size == "medium" else 30)
        s = min(py - 14 - top, w * 2 // 5)
        self.cover = (m, top, s)
        cx = m + s + (16 if self.size == "medium" else 12)
        cw = w - m - cx
        text_h = py - 12 - top + 4
        need = self._text_need()
        if text_h < need:
            self.extras = False
        self.text = (cx, top - 4, cw, text_h)
        self.progress = (m, py, w - 2 * m)
        self.transport = (m, trans_y)
        end = m + 2 * self.ring + self.play + 2 * self.gap
        right = w - m
        vx = end + (24 if self.size == "medium" else 16)
        vw = min(220, right - vx)
        alone, over, under = self._rows(trans_y)
        self.volume = (right - vw, vw, alone, over, under)
        self.codec = self.size == "medium"
        if self.switch:
            self.switch_at = ("right", 4 + strip // 2 - 13)

    def _band(self, y0, y1):
        """``(x, width)``: the band rows *y0* to *y1* can use: the screen
        less its margins, or on a round screen the inside of the circle,
        clear of the Home button on the diagonal at the top right."""
        w, m = self.w, self.m
        if not self.round:
            return m, w - 2 * m
        r = w // 2
        reach = r - ROUND_MARGIN
        half = r
        for y in (y0, y1):
            dy = r - y
            half = min(half, int(max(0, reach * reach - dy * dy) ** 0.5))
        x0, x1 = r - half, r + half
        hx, hy, d = self.home
        if y0 < hy + d and y1 > hy:
            x1 = min(x1, hx - 6)
        return x0, max(0, x1 - x0)

    def _stack(self):
        w, h, m = self.w, self.h, self.m
        medium = self.size == "medium"
        # applibs.app's round Home button: a circle on the diagonal at the top right.
        d = max(36, w // 6)
        off = int((w // 2 - 4 - d / 2) * 0.7071)
        self.home = (w // 2 + off - d // 2, w // 2 - off - d // 2, d)
        top = CAP if self.round else m
        bottom = h - (h // 14 if self.round else m)
        g = 8 if medium else 3
        # The setting's row. Beside the Home button on a small round screen
        # there's no room for its label: an icon stands for it.
        self.switch_icon = False
        if self.switch:
            bw = self._band(top, top + 36)[1]
            self.switch_icon = bw - 10 - 48 < 90
        switch_h = self.switch_h = (30 if self.switch_icon else 36) if self.switch else 0
        rows = {"source": 22, "times": 34 if medium else 28, "volume": 30}

        def room():
            used = switch_h + self._text_need() + self.play + sum(rows.values()) + g * (len(rows) + 2)
            return bottom - top - used

        # What goes when there isn't room, least missed first.
        for drop in ("extras", "eyebrow", "source", "codec", "times"):
            if room() >= 48 or (drop != "extras" and room() >= 0):
                break
            if drop == "extras":
                self.extras = False
            elif drop == "eyebrow":
                self.eyebrow = False
            elif drop == "source":
                del rows["source"]
            elif drop == "codec":
                self.codec = False
            else:
                rows["times"] = 12
                self.times = False
        if not medium:
            self.codec = False  # no room for the stream's details between the times
        y = top
        self.center = True
        if self.switch:
            self.switch_at = ("center", y) + self._band(y, y + switch_h)
            y += switch_h
        if "source" in rows:
            x, bw = self._band(y, y + 22)
            self.source = (x + 8, y, bw - 16)
            y += 22 + g
        else:
            self.source = None
        # The cover takes what's left, kept clear of the Home button.
        s = max(0, min(room() - g, w // 2))
        if self.round and s:
            hx, hy, hd = self.home
            if y < hy + hd:
                s = min(s, 2 * (hx - 6 - w // 2))
        # The receiver also uses this square for its pairing and call icons.
        if s < (32 if self.switch and not self.round else 48):
            s = 0
        y += max(0, room() - g - s) // 2  # what's spare goes above and below
        self.cover = ((w - s) // 2, y, s)
        if s:
            y += s + g
        need = self._text_need()
        x, bw = self._band(y, y + need)
        self.text = (x, y, bw, need)
        y += need + g
        th = rows["times"]
        x, bw = self._band(y, y + th)
        self.progress = (x + 8, y + 3, bw - 16)
        y += th + g
        # The volume on a row of its own, shuffle and repeat at its ends,
        # then the transport at the bottom, where round buttons fit a round
        # screen best.
        x, bw = self._band(y, y + rows["volume"])
        vw = min(bw - 2 * MODE_HIT, 240)
        mid = y + rows["volume"] // 2
        vx = (w - vw) // 2
        self.volume = (vx, vw, mid, mid, mid)
        self.modes = (vx - MODE_HIT, vx + vw - 4)
        y += rows["volume"] + g
        row = 2 * self.ring + self.play + 2 * self.gap
        self.transport = ((w - row) // 2, y)
        self.bottom = bottom


class NowPlaying:
    """The now-playing screen in *root*, laid out by *lay* (a `Layout`).

    *on* maps ``"play"``, ``"next"`` and ``"previous"`` to what the
    transport's buttons do, ``"volume"`` to what the slider does (it's given
    the new value), and optionally ``"seek"``, which a held skip button
    calls with -1 or 1 and then 0 when it's let go. *mark* names the glyph
    beside the source's name. *bands* is how many spectrum bars go under
    the cover while `set_bars` has them on. The slider runs from 0 to
    *volume_max*.

    A subclass builds what's its own after this, then calls `set_accent`.
    """

    def __init__(self, root, lay, on, mark="bluetooth", bands=12, volume_max=127):
        self.root = root
        self.lay = lay
        self.on = on
        self.accent = TEAL
        self.keep = {}
        self._dragging = False
        self._title_text = None
        self._pos_text = None
        self._playing = False
        self.bars_on = False  # the spectrum under a smaller cover
        self._track_on = False
        self._bars_shown = False
        root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        root.set_style_bg_opa(lv.OPA.COVER, 0)
        root.set_style_bg_grad_dir(lv.GRAD_DIR.VER, 0)
        root.set_style_bg_grad_color(lv.color_hex(BG), 0)
        root.set_style_bg_main_stop(0, 0)
        root.set_style_bg_grad_stop(230, 0)

        self._build_cover(*lay.cover)
        self._build_source(mark)
        self._build_text()
        self._build_progress()
        self._build_transport()
        self._build_volume(volume_max)
        self.bars = None
        if bands:
            x, y, w, h = lay.bars or (0, 0, bands * 2, 4)
            self.bars = SpectrumBars(root, x, y, w, h, BLACK, bands=bands, gap=w // bands * 3 // 5, color=TEAL)
            show(self.bars.obj, False)

    # -- building -------------------------------------------------------

    def _build_cover(self, x, y, s):
        b = self.cover_box = box(self.root, x, y, s, s)
        b.set_style_radius(18, 0)
        b.set_style_clip_corner(True, 0)
        b.set_style_bg_opa(lv.OPA.COVER, 0)
        b.set_style_bg_color(lv.color_hex(0x141A26), 0)
        b.set_style_bg_grad_color(lv.color_hex(0x0E121A), 0)
        b.set_style_bg_grad_dir(lv.GRAD_DIR.VER, 0)
        # A glow in the cover's own colour. Only a new cover redraws it: the
        # spectrum and the progress bar are clear of it.
        b.set_style_shadow_width(40, 0)
        b.set_style_shadow_offset_y(10, 0)
        b.set_style_shadow_opa(0, 0)
        self.art = lv.image(b)
        self.art.set_size(s, s)
        self.art.set_inner_align(lv.image.ALIGN.STRETCH)
        self.art.set_antialias(True)
        show(self.art, False)
        self.note = glyphs.tinted(b, "note", max(8, s * 2 // 5), lv.color_hex(0x3A4458))
        self.note.center()
        # A hairline on top of the art, so a dark cover still has an edge.
        edge = self.edge = box(self.root, x, y, s, s)
        edge.set_style_radius(18, 0)
        edge.set_style_border_width(1, 0)
        edge.set_style_border_color(lv.color_hex(0xFFFFFF), 0)
        edge.set_style_border_opa(36, 0)

    def move_cover(self, x, y, s):
        """Put the cover at *x*, *y*, *s* pixels square."""
        for o in (self.cover_box, self.edge):
            o.set_pos(x, y)
            o.set_size(s, s)
        self.art.set_size(s, s)
        self.note.center()

    def _build_source(self, mark):
        lay = self.lay
        root = self.root
        if lay.source is None:
            # No room for the source's line: its parts are made, and stay hidden.
            root = box(self.root, 0, 0, 1, 1)
            show(root, False)
        self.src_root = root
        cx, sy, cw = lay.source or (0, 0, COLUMN)
        self.src_mark = glyphs.tinted(root, mark, 18, lv.color_hex(MUTED))
        self.src_mark.set_pos(cx - 3, sy)
        self.src_name = label(root, F_SMALL, MUTED)
        self.src_room = 150 if cw >= COLUMN else cw * 3 // 5  # where the line's right-hand part starts
        if cw < COLUMN:
            self.src_name.set_size(self.src_room - 24, F_SMALL.get_line_height())
            self.src_name.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.src_name.set_pos(cx + 18, sy + 1)

    def _build_text(self):
        # What's playing, top down, each line only when it has something.
        lay = self.lay
        tx, ty, tw, th = lay.text
        col = self.text = box(self.root, tx, ty, tw, th)
        col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        col.set_style_pad_row(6, 0)
        if lay.center:
            col.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        tf, af, bf, mf = lay.fonts
        self.eyebrow = label(col, F_SMALL, TEAL, 2)
        self.title = label(col, tf, TEXT)
        self.title.set_width(tw)
        self.title.set_style_text_line_space(-2, 0)
        self.title_font = tf
        self.artist = label(col, af, SUB)
        self.artist.set_width(tw)
        self.artist.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.album = label(col, bf, MUTED)
        self.album.set_width(tw)
        self.album.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.meta = label(col, mf, MUTED, 1)
        self.meta.set_width(tw)
        self.meta.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.hint = label(col, F_BODY if lay.size != "small" else F_SMALL, SUB)
        self.hint.set_width(tw)
        self.hint.set_style_text_line_space(4, 0)
        if lay.center:
            for lbl in (self.title, self.artist, self.album, self.meta, self.hint):
                lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)

    def _build_progress(self):
        x, y, w = self.lay.progress
        root = self.root
        self.track = box(root, x, y, w, 2)
        self.track.set_style_bg_opa(lv.OPA.COVER, 0)
        self.track.set_style_bg_color(lv.color_hex(LINE), 0)
        self.track.set_style_radius(1, 0)
        self.fill = box(self.track, 0, 0, 0, 2)
        self.fill.set_style_bg_opa(lv.OPA.COVER, 0)
        self.fill.set_style_radius(1, 0)
        self.head = box(root, x - 4, y - 3, 8, 8)
        self.head.set_style_bg_opa(lv.OPA.COVER, 0)
        self.head.set_style_radius(lv.RADIUS_CIRCLE, 0)
        self.head.set_style_bg_color(lv.color_hex(TEXT), 0)
        font = F_TINY if self.lay.size == "small" else F_SMALL
        tw = 120 if w >= COLUMN else 56
        self.t_pos = label(root, font, MUTED, 1)
        self.t_len = label(root, font, MUTED, 1)
        self.t_pos.set_pos(x, y + 10)
        self.t_len.set_width(tw)
        self.t_len.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
        self.t_len.set_pos(x + w - tw, y + 10)
        # The stream's details, between the two times, on one line.
        self.codec = label(root, font, MUTED)
        self.codec.set_size(w - 140, font.get_line_height())
        self.codec.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.codec.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.codec.set_pos(x + 70, y + 10)

    def _build_transport(self):
        lay = self.lay
        x, y = lay.transport
        small, big, gap = lay.ring, lay.play, lay.gap
        on = self.on
        seek = on.get("seek")
        dy = (big - small) // 2
        self.prev = RingButton(self.root, x, y + dy, small, BLACK, icon=glyphs.image("previous", small * 3 // 8),
                               on_press=lambda b: on["previous"](), color=0xDCE3EC, ring=1, hit=small + 28,
                               on_hold=(lambda b, held: seek(-1 if held else 0)) if seek else None)
        self.play = RingButton(self.root, x + small + gap, y, big, BLACK, icon=glyphs.image("play", big * 3 // 8),
                               on_press=lambda b: on["play"](), color=TEAL, ring=2, hit=big + 20)
        self.next = RingButton(self.root, x + small + gap + big + gap, y + dy, small, BLACK,
                               icon=glyphs.image("next", small * 3 // 8),
                               on_press=lambda b: on["next"](), color=0xDCE3EC, ring=1, hit=small + 28,
                               on_hold=(lambda b, held: seek(1 if held else 0)) if seek else None)

    def _build_volume(self, top):
        x, w, y = self.lay.volume[:3]
        root = self.root
        self.vol_mark = glyphs.tinted(root, "volume", 22, lv.color_hex(MUTED))
        self.vol_mark.set_pos(x, y - 9)
        s = self.vol = lv.slider(root)
        s.set_range(0, top)
        s.set_pos(x + 34, y)
        s.set_size(w - 34 - 8, 4)
        s.set_ext_click_area(22)
        s.set_style_bg_opa(lv.OPA.COVER, lv.PART.MAIN)
        s.set_style_bg_color(lv.color_hex(LINE), lv.PART.MAIN)
        s.set_style_radius(2, lv.PART.MAIN)
        s.set_style_radius(2, lv.PART.INDICATOR)
        s.set_style_bg_color(lv.color_hex(TEXT), lv.PART.KNOB)
        s.set_style_pad_all(6, lv.PART.KNOB)
        s.set_style_shadow_width(0, lv.PART.KNOB)
        s.set_style_border_width(0, lv.PART.KNOB)
        s.set_style_outline_width(0, lv.PART.KNOB)
        s.set_style_outline_width(0, lv.PART.MAIN | lv.STATE.FOCUSED)
        s.add_event_cb(self._vol_event, lv.EVENT.ALL, None)

    def _vol_event(self, e):
        code = e.get_code()
        if code == lv.EVENT.PRESSED:
            self._dragging = True
        elif code == lv.EVENT.VALUE_CHANGED:
            self.on["volume"](self.vol.get_value())
        elif code in (lv.EVENT.RELEASED, lv.EVENT.PRESS_LOST):
            self._dragging = False

    # -- what the app calls ---------------------------------------------

    def set_accent(self, rgb):
        """Take *rgb* as the screen's colour: from the cover, or the default."""
        self.accent = rgb
        c = lv.color_hex(rgb)
        self.root.set_style_bg_color(lv.color_hex(mix(BG, rgb, 0.14)), 0)
        self.eyebrow.set_style_text_color(c, 0)
        self.fill.set_style_bg_color(c, 0)
        self.play.set_color(rgb)
        if self.bars is not None:
            self.bars.set_color(mix(BG, rgb, 0.85))
        self.vol.set_style_bg_color(c, lv.PART.INDICATOR)

    def show_eyebrow(self, word):
        """*word* over the title, such as NOW PLAYING, or nothing for ``""``."""
        self.eyebrow.set_text(word)
        show(self.eyebrow, bool(word) and self.lay.eyebrow)

    def show_playing(self, playing):
        """The middle button: pause while *playing*, else play."""
        if playing != self._playing:
            self._playing = playing
            self.play.set_icon(glyphs.image("pause" if playing else "play", self.play.obj.get_width() * 3 // 8))

    def show_position(self, pos, length):
        """*pos* of *length* milliseconds on the progress line, or none for a
        *pos* of None."""
        if pos is None or not length:
            show(self.head, False)
            self.fill.set_width(0)
            self.t_pos.set_text("")
            self.t_len.set_text(clock(length) if length else "")
            self._pos_text = None
            return
        text = clock(pos)
        if text == self._pos_text:
            return
        self._pos_text = text
        w = self.track.get_width()
        px = w * min(pos, length) // length
        self.fill.set_width(px)
        show(self.head, True)
        self.head.set_x(self.lay.progress[0] + px - 4)
        self.t_pos.set_text(text)
        self.t_len.set_text(clock(length))

    def show_volume(self, v):
        """The slider at *v*, unless a finger is on it."""
        if not self._dragging:
            self.vol.set_value(v, False)

    def show_cover(self, pixels, w, h):
        """Show the cover, RGB565 *pixels* of *w* x *h*, or None for none."""
        if pixels is None:
            self._cover_shown(False)
            self.set_accent(TEAL)
            return
        dsc = lv.image_dsc_t()
        dsc.header.magic = lv.IMAGE_HEADER_MAGIC
        dsc.header.cf = lv.COLOR_FORMAT.RGB565
        dsc.header.w = w
        dsc.header.h = h
        dsc.header.stride = w * 2
        dsc.data_size = w * h * 2
        dsc.data = pixels
        self.keep["art"] = (dsc, pixels)  # LVGL holds a pointer, not a reference
        self.art.set_src(dsc)
        self._cover_shown(True)
        self.set_accent(accent_of(pixels, w, h))
        self.cover_box.set_style_shadow_color(lv.color_hex(self.accent), 0)
        self.cover_box.set_style_shadow_opa(90, 0)

    def set_bars(self, on):
        """With *on*, the spectrum under a smaller cover, while a track shows;
        without, or where the cover has no room to give, the cover takes the
        whole space. For when there's audio to show and when there isn't."""
        self.bars_on = bool(on) and self.bars is not None and self.lay.small is not None
        self._place_bars()

    def _place_bars(self):
        on = self.bars_on and self._track_on
        if on == self._bars_shown:
            return
        self._bars_shown = on
        self.move_cover(*(self.lay.small if on else self.lay.cover))
        show(self.bars.obj, on)
        if not on:
            self.bars.clear()

    def show_levels(self, levels):
        """Move the spectrum's bars toward *levels*, 0 to 1."""
        if self.bars is not None:
            self.bars.set_levels(levels)

    # -- inside ---------------------------------------------------------

    def _cover_shown(self, on):
        show(self.art, on)
        show(self.note, not on)
        if not on:
            self.cover_box.set_style_shadow_opa(0, 0)

    def _set_title(self, text):
        if text == self._title_text:
            return
        self._title_text = text
        t = self.title
        t.set_long_mode(lv.label.LONG_MODE.WRAP)
        t.set_height(lv.SIZE_CONTENT)
        t.set_text(text)
        t.update_layout()
        most = self.lay.title_lines * self.title_font.get_line_height()
        if t.get_height() > most + 4:
            t.set_long_mode(lv.label.LONG_MODE.DOTS)
            t.set_height(most)

    def _lines(self, artist, album, meta, hint):
        extras = self.lay.extras
        for lbl, text in ((self.artist, artist), (self.album, album if extras else ""),
                          (self.meta, meta if extras else ""), (self.hint, hint)):
            lbl.set_text(text or "")
            show(lbl, bool(text))

    def _playback(self, on, transport=None):
        """Show the progress and spectrum while a track is loaded; the
        transport and volume while *transport* (*on* when it's None)."""
        lay = self.lay
        show(self.track, on)
        for o in (self.t_pos, self.t_len):
            show(o, on and lay.times)
        show(self.codec, on and lay.codec)
        self._track_on = on
        self._place_bars()
        if not on:
            show(self.head, False)
            self._pos_text = None
        t = on if transport is None else transport
        for b in (self.prev, self.play, self.next):
            show(b.obj, t)
        for o in (self.vol, self.vol_mark):
            show(o, t)
