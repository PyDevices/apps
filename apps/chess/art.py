# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Chess's pictures: turned Staunton pieces and wooden or stone boards,
drawn by svgio once per square size and kept as LVGL images.

Each piece is an SVG on a 100-unit square, lit from the upper left: a
gradient across it for the turned wood or polished stone, a soft sheen on
its rounded parts, a darker line round it and a shadow under its foot. A
`Theme` names the board's two woods (or marbles) and the pieces' two
materials. `Pictures` draws a theme's board and its twelve pieces at one
square size, the first time they're asked for, so a move never parses an
SVG.

The shapes keep to what every svgio draws the same way: paths, circles,
ellipses, rectangles, and linear and radial gradients with their stops'
opacity.
"""

import lvgl as lv
import svgio

from .engine import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK

_HEAD = '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="%s">'


class Theme:
    """A board and a set of pieces.

    ``squares`` is ``(light, dark)``, each a dict with ``base`` and ``grain``
    colours and ``kind`` (``"wood"`` or ``"marble"``). ``pieces`` is
    ``(white, black)``, each a dict of the material's ``edge`` (its shaded
    side), ``body``, ``shine`` and ``line`` colours.
    """

    def __init__(self, name, squares, pieces, frame, mark):
        self.name = name
        self.squares = squares
        self.pieces = pieces
        self.frame = frame
        self.mark = mark  # the colour of a selected square and the last move


_BOXWOOD = {"edge": "#9A6A35", "body": "#E9C88E", "shine": "#FFF3D6", "line": "#5C3B17"}
_EBONY = {"edge": "#0D0806", "body": "#3A2A22", "shine": "#9C8576", "line": "#000000"}
_ROSE = {"edge": "#2A0D07", "body": "#6B2A1A", "shine": "#D08B6E", "line": "#1A0603"}
_ALABASTER = {"edge": "#A9A39A", "body": "#F1EEE8", "shine": "#FFFFFF", "line": "#6E6860"}
_ONYX = {"edge": "#050608", "body": "#2C3036", "shine": "#A6B0BC", "line": "#000000"}

THEMES = (
    Theme("Walnut",
          ({"kind": "wood", "base": "#E3C48F", "grain": "#B88A52"},
           {"kind": "wood", "base": "#7A4B2A", "grain": "#4A2A14"}),
          (_BOXWOOD, _EBONY), 0x3B2414, 0x6FD3FF),
    Theme("Rosewood",
          ({"kind": "wood", "base": "#EFD9B4", "grain": "#C9A97A"},
           {"kind": "wood", "base": "#8E3B2A", "grain": "#5A1F14"}),
          (_BOXWOOD, _ROSE), 0x3A1610, 0xFFD166),
    Theme("Marble",
          ({"kind": "marble", "base": "#ECE9E2", "grain": "#9C978C"},
           {"kind": "marble", "base": "#4E6B62", "grain": "#22342E"}),
          (_ALABASTER, _ONYX), 0x26302C, 0xFF9F1C),
)

# The parts every piece stands on: a foot with two rings, as a lathe turns it.
_FOOT = ('<ellipse cx="50" cy="93" rx="36" ry="5" fill="#000" fill-opacity="0.35"/>'
         '<path d="M17 92 C17 86 20 83 26 82 L74 82 C80 83 83 86 83 92 Z" {f}/>'
         '<path d="M24 82 C24 78 27 76 31 75.5 L69 75.5 C73 76 76 78 76 82 Z" {f}/>')

# Each body sits on the foot. The knight's is its own: a horse's head
# looking left, with a mane down its neck.
_BODIES = {
    PAWN: ('<path d="M35 76 C38 68 42 60 43 54 L57 54 C58 60 62 68 65 76 Z" {f}/>'
           '<ellipse cx="50" cy="53" rx="15" ry="4.2" {f}/>'
           '<circle cx="50" cy="37.5" r="13.5" {f}/>'
           '<circle cx="45" cy="32" r="6.5" {s}/>'),
    ROOK: ('<path d="M31 76 C33 66 34 54 34 43 L66 43 C66 54 67 66 69 76 Z" {f}/>'
           '<path d="M29 44 L71 44 L69 39 L31 39 Z" {f}/>'
           '<path d="M28 39 L28 19 L37 19 L37 26 L45.5 26 L45.5 19 L54.5 19 L54.5 26 L63 26 L63 19 L72 19 L72 39 Z" {f}/>'
           '<path d="M36 70 L64 70" {l}/>'
           '<path d="M33 31 C37 30 39 30 41 31" {l}/>'),
    BISHOP: ('<path d="M33 76 C38 70 43 64 44 58 L56 58 C57 64 62 70 67 76 Z" {f}/>'
             '<ellipse cx="50" cy="57" rx="15" ry="4" {f}/>'
             '<ellipse cx="50" cy="52" rx="11" ry="3" {f}/>'
             '<path d="M50 14 C59 22 64 32 63 40 C62 47 57 50 50 50 C43 50 38 47 37 40 C36 32 41 22 50 14 Z" {f}/>'
             '<path d="M55 25 L47 37" {l}/>'
             '<circle cx="50" cy="12" r="4.5" {f}/>'
             '<ellipse cx="44" cy="31" rx="4" ry="8" {s}/>'),
    QUEEN: ('<path d="M31 76 C37 68 42 58 43 48 L57 48 C58 58 63 68 69 76 Z" {f}/>'
            '<ellipse cx="50" cy="48" rx="17" ry="4.5" {f}/>'
            '<path d="M34 44 L28 21 L38 32 L44 17 L50 31 L56 17 L62 32 L72 21 L66 44 Z" {f}/>'
            '<circle cx="28" cy="20" r="3.6" {f}/><circle cx="44" cy="15.5" r="3.6" {f}/>'
            '<circle cx="56" cy="15.5" r="3.6" {f}/><circle cx="72" cy="20" r="3.6" {f}/>'
            '<circle cx="50" cy="24" r="4.5" {f}/>'
            '<path d="M36 41 L64 41" {l}/>'
            '<ellipse cx="42" cy="62" rx="3" ry="9" {s}/>'),
    KING: ('<path d="M31 76 C37 68 42 58 43 48 L57 48 C58 58 63 68 69 76 Z" {f}/>'
           '<ellipse cx="50" cy="48" rx="17" ry="4.5" {f}/>'
           '<path d="M35 44 C33 36 34 29 39 26 L61 26 C66 29 67 36 65 44 Z" {f}/>'
           '<path d="M40 27 C42 21 46 19 50 19 C54 19 58 21 60 27 Z" {f}/>'
           '<path d="M47 20 L47 13.5 L42 13.5 L42 8.5 L47 8.5 L47 3.5 L53 3.5 L53 8.5 L58 8.5 L58 13.5 L53 13.5 L53 20 Z" {f}/>'
           '<path d="M36 40 L64 40" {l}/>'
           '<ellipse cx="42" cy="62" rx="3" ry="9" {s}/><ellipse cx="42" cy="33" rx="3" ry="5" {s}/>'),
    KNIGHT: ('<path d="M30 76 C31 68 36 62 40 58 C34 58 28 60 24 57 C20 54 19 49 22 45 '
             'C26 39 31 33 35 27 C37 22 40 19 42 16 L44 8 L49 15 C52 14 55 14 57 15 L60 9 L62 18 '
             'C70 24 74 34 74 46 C74 58 70 68 70 76 Z" {f}/>'
             '<path d="M62 18 C69 27 72 38 71 50 C70 60 67 68 67 75" fill="none" stroke="{line}" stroke-width="1.6" stroke-opacity="0.55"/>'
             '<path d="M64 24 L67 23 M66 31 L70 30 M68 38 L72 38 M68 46 L72 47 M68 54 L71 56" stroke="{line}" stroke-width="1.4" stroke-opacity="0.5" fill="none"/>'
             '<ellipse cx="43" cy="28" rx="2.6" ry="2" fill="{line}"/>'
             '<path d="M25 50 C26 48 28 47 29 48" fill="none" stroke="{line}" stroke-width="1.6"/>'
             '<path d="M40 58 C44 52 46 46 46 40" fill="none" stroke="{line}" stroke-width="1.2" stroke-opacity="0.45"/>'
             '<path d="M32 33 C36 27 40 22 44 18" fill="none" stroke="{shine}" stroke-width="3" stroke-opacity="0.45" stroke-linecap="round"/>'),
}

_NAMES = {PAWN: "pawn", ROOK: "rook", KNIGHT: "knight", BISHOP: "bishop", QUEEN: "queen", KING: "king"}


def piece_svg(kind, material):
    """One piece's SVG text: *kind* is the engine's piece number (no
    colour), *material* one of a `Theme`'s ``pieces``."""
    m = material
    defs = ('<defs>'
            '<linearGradient id="g" gradientUnits="userSpaceOnUse" x1="16" y1="0" x2="84" y2="0">'
            '<stop offset="0" stop-color="{edge}"/><stop offset="0.3" stop-color="{shine}"/>'
            '<stop offset="0.52" stop-color="{body}"/><stop offset="1" stop-color="{edge}"/>'
            '</linearGradient>'
            '<radialGradient id="s" gradientUnits="objectBoundingBox" cx="0.5" cy="0.5" r="0.5">'
            '<stop offset="0" stop-color="#fff" stop-opacity="0.75"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
            '</radialGradient></defs>')
    fill = 'fill="url(#g)" stroke="{line}" stroke-width="1.5" stroke-linejoin="round"'
    sheen = 'fill="url(#s)"'
    line = 'fill="none" stroke="{line}" stroke-width="1.2" stroke-opacity="0.6"'
    body = (_FOOT + _BODIES[kind]).replace("{f}", fill).replace("{s}", sheen).replace("{l}", line)
    text = defs + body
    for key in ("edge", "body", "shine", "line"):
        text = text.replace("{" + key + "}", m[key])
    return text


def _rng(seed):
    """A tiny deterministic random source, so a theme's grain is the same every time."""
    state = [seed & 0x7FFFFFFF or 1]

    def next_float():
        state[0] = (state[0] * 1103515245 + 12345) & 0x7FFFFFFF
        return state[0] / 0x7FFFFFFF

    return next_float


def board_svg(theme, square):
    """The board's SVG text at *square* pixels a square, eight squares a side."""
    size = square * 8
    rnd = _rng(len(theme.name) * 7919 + square)
    out = [_HEAD % (size, size, "0 0 %d %d" % (size, size))]
    out.append("<defs>")
    for n, wood in enumerate(theme.squares):
        out.append('<linearGradient id="w%d" x1="0" y1="0" x2="1" y2="1">'
                   '<stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>'
                   % (n, wood["base"], _shade(wood["base"], 0.86)))
    out.append("</defs>")
    s = square
    for row in range(8):
        for col in range(8):
            dark = (row + col) % 2
            wood = theme.squares[dark]
            x = col * s
            y = row * s
            out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="url(#w%d)"/>' % (x, y, s, s, dark))
            if wood["kind"] == "wood":
                out.append(_grain(x, y, s, wood["grain"], bool(dark), rnd))
            else:
                out.append(_veins(x, y, s, wood["grain"], rnd))
    # A thin bevel round the whole board.
    out.append('<rect x="0.5" y="0.5" width="%d" height="%d" fill="none" stroke="#000" stroke-opacity="0.45"/>' % (size - 1, size - 1))
    out.append("</svg>")
    return "".join(out)


def _grain(x, y, s, colour, across, rnd):
    """A square's wood grain: fine wavy lines, along it or across it, so
    neighbouring squares look cut from different boards."""
    lines = 7 + int(rnd() * 4)
    width = max(0.5, s / 60)
    parts = []
    for k in range(lines):
        at = (k + 0.3 + rnd() * 0.5) * s / lines
        amp = (rnd() - 0.5) * s * 0.12
        drift = (rnd() - 0.5) * s * 0.06
        if across:
            a, b = x + at, x + at + drift
            mid = x + at + amp
            d = "M%.1f %d Q%.1f %.1f %.1f %d" % (a, y, mid, y + s / 2, b, y + s)
        else:
            a, b = y + at, y + at + drift
            mid = y + at + amp
            d = "M%d %.1f Q%.1f %.1f %d %.1f" % (x, a, x + s / 2, mid, x + s, b)
        opacity = 0.12 + rnd() * 0.25
        w = width * (0.6 + rnd() * 1.4)
        parts.append('<path d="%s" fill="none" stroke="%s" stroke-width="%.2f" stroke-opacity="%.2f"/>' % (d, colour, w, opacity))
    return "".join(parts)


def _veins(x, y, s, colour, rnd):
    """A square of marble: a cloud of soft mottling and one or two fine
    veins running across it at a slant, as cut stone shows them."""
    parts = []
    for _ in range(3):
        parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" fill-opacity="%.2f"/>'
                     % (x + rnd() * s, y + rnd() * s, s * (0.12 + rnd() * 0.18), colour, 0.05 + rnd() * 0.06))
    for _ in range(1 + int(rnd() * 2)):
        x0 = x + rnd() * s * 0.6
        x1 = x0 + s * (0.2 + rnd() * 0.4)
        bend = (rnd() - 0.5) * s * 0.25
        d = "M%.1f %d C%.1f %.1f %.1f %.1f %.1f %d" % (
            x0, y, x0 + (x1 - x0) * 0.33 + bend, y + s * 0.33, x0 + (x1 - x0) * 0.66 - bend, y + s * 0.66, min(x1, x + s), y + s)
        parts.append('<path d="%s" fill="none" stroke="%s" stroke-width="%.2f" stroke-opacity="%.2f"/>'
                     % (d, colour, max(0.5, s / 70) * (0.6 + rnd()), 0.25 + rnd() * 0.3))
    return "".join(parts)


def _shade(hex_colour, k):
    v = int(hex_colour[1:], 16)
    r = min(255, int(((v >> 16) & 255) * k))
    g = min(255, int(((v >> 8) & 255) * k))
    b = min(255, int((v & 255) * k))
    return "#%02X%02X%02X" % (r, g, b)


def glow_svg():
    """The red glow under a king in check, on a 100-unit square."""
    return ('<defs><radialGradient id="r" cx="50" cy="50" r="50" gradientUnits="userSpaceOnUse">'
            '<stop offset="0" stop-color="#FF2A1A" stop-opacity="0.95"/>'
            '<stop offset="0.55" stop-color="#FF3B1F" stop-opacity="0.55"/>'
            '<stop offset="1" stop-color="#FF3B1F" stop-opacity="0"/></radialGradient></defs>'
            '<circle cx="50" cy="50" r="50" fill="url(#r)"/>')


#: The working memory a decoder gets while it draws a theme: room for the
#: board's thousands of small blocks, as Backline's art takes.
DECODER_MEMORY = 96 * 1024


def _decoder():
    try:
        return svgio.SvgDecoder(memory=DECODER_MEMORY)
    except TypeError:
        return svgio.SvgDecoder()


def _image(decoder, text, px, alpha=True):
    """Draw SVG *text* at *px* pixels wide; return ``(dsc, data)``."""
    if isinstance(text, str):
        text = text.encode()
    w, h = decoder.open(text, width=px)
    n = w * h
    data = bytearray(n * (3 if alpha else 2))
    if alpha:
        view = memoryview(data)
        decoder.decode(view[: n * 2], view[n * 2:])
    else:
        decoder.decode(data)
    dsc = lv.image_dsc_t()
    dsc.header.magic = lv.IMAGE_HEADER_MAGIC
    dsc.header.cf = lv.COLOR_FORMAT.RGB565A8 if alpha else lv.COLOR_FORMAT.RGB565
    dsc.header.w = w
    dsc.header.h = h
    dsc.header.stride = w * 2
    dsc.data_size = len(data)
    dsc.data = data
    return dsc, data


class Pictures:
    """A theme's board and pieces at one square size, drawn as asked for.

    ``board()`` is the whole board's image source; ``piece(code)`` a
    piece's, by the engine's number with the colour in its low bit;
    ``glow()`` the check glow's. Each is drawn once and kept until
    `forget`.
    """

    def __init__(self, theme, square):
        self.theme = theme
        self.square = square
        self._kept = {}

    def _get(self, key, make):
        hit = self._kept.get(key)
        if hit is None:
            decoder = _decoder()
            try:
                hit = make(decoder)
            finally:
                close = getattr(decoder, "close", None)
                if close is not None:
                    close()
            self._kept[key] = hit
        return hit[0]

    def board(self):
        return self._get("board", lambda d: _image(d, board_svg(self.theme, self.square), self.square * 8, alpha=False))

    def piece(self, code):
        def make(d):
            text = _HEAD % (self.square, self.square, "0 0 100 100") + piece_svg(code & 14, self.theme.pieces[code & 1]) + "</svg>"
            return _image(d, text, self.square)

        return self._get(code, make)

    def glow(self):
        px = self.square * 3 // 2
        return self._get("glow", lambda d: _image(d, _HEAD % (px, px, "0 0 100 100") + glow_svg() + "</svg>", px))

    def forget(self):
        """Let every picture go."""
        self._kept.clear()


def piece_name(code):
    """``"white knight"`` for the engine's number."""
    return ("black " if code & 1 else "white ") + _NAMES[code & 14]
