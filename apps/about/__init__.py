# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""About: what this board is and the software on it.

One scrolling page of cards: the board's name and chip, the firmware and
OmniPython versions, each installed package's version, memory and storage,
the network and its address, then the open-source licences and credits,
the firmware's own among them.
Info is the page for how the board is doing now; this is the page for what
it is. A line is left out when this platform can't say it.

`rows` returns the same facts as lists, so the REPL can print them::

    >>> import apps.about
    >>> apps.about.rows()
"""

import lvgl as lv

from appkit import shell
from touchkit import net, ui

from ..info import stats
from . import facts
from .credits import SECTIONS

_SIZES = tuple(range(12, 50, 2))  # the Montserrat sizes LVGL builds


def rows():
    """The page as ``[(card title, [(name, value), ...]), ...]``, without opening it.

    The licences card is not here: it is text, not rows (`facts.installed_licences`,
    `facts.firmware_notices`, `facts.notices` and `credits.SECTIONS`).
    """
    s = stats()
    cards = [
        ("Board", facts.board_rows(s, net.hostname())),
        ("Firmware", facts.firmware_rows(s)),
        ("Packages", facts.packages()),
        ("Memory and storage", facts.memory_rows()),
        ("Network", facts.network_rows(s.get("ip"))),
    ]
    return [(title, r) for title, r in cards if r]


def _font(short, share):
    """The largest Montserrat this firmware has at or below *short* / *share*, or its smallest."""
    limit = short // share
    best = None
    for size in _SIZES:
        font = getattr(lv, "font_montserrat_%d" % size, None)
        if font is not None and (best is None or size <= limit):
            best = font
    return best or lv.font_get_default()


def _card(parent, pad):
    c = lv.obj(parent)
    c.set_width(lv.pct(100))
    c.set_height(lv.SIZE_CONTENT)
    c.set_style_bg_color(ui.PANEL, 0)
    c.set_style_text_color(ui.WHITE, 0)
    c.set_style_border_width(0, 0)
    c.set_style_radius(pad * 2, 0)
    c.set_style_pad_all(pad, 0)
    c.set_style_pad_gap(pad // 2, 0)
    c.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    c.remove_flag(lv.obj.FLAG.SCROLLABLE)
    c.add_flag(lv.obj.FLAG.EVENT_BUBBLE)  # a drag that starts on a card scrolls the page
    return c


def _heading(card, text):
    return ui.label(card, text, None, ui.ACCENT)


def _row(card, key, value, pad):
    row = ui.plain(lv.obj(card))
    row.set_width(lv.pct(100))
    row.set_height(lv.SIZE_CONTENT)
    row.set_flex_flow(lv.FLEX_FLOW.ROW)
    row.set_style_pad_column(pad, 0)  # a key never runs into its value
    row.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
    k = ui.label(row, key, None, ui.MUTED)
    k.set_width(lv.SIZE_CONTENT)
    v = lv.label(row)
    v.set_text(value)
    v.set_flex_grow(1)
    v.set_long_mode(lv.label.LONG_MODE.WRAP)
    v.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)


def _text(card, text, color):
    t = ui.label(card, facts.reflow(text), None, color)
    t.set_width(lv.pct(100))
    t.set_long_mode(lv.label.LONG_MODE.WRAP)
    return t


def main(scope):
    W, H = scope.size
    short = min(W, H)
    root = scope.root
    root.set_style_bg_color(ui.BG, 0)
    root.set_style_bg_opa(lv.OPA.COVER, 0)
    pad = max(4, short // 40)
    # A round screen keeps to the square inside its circle.
    side = W * 3 // 20 if shell.is_round() else pad

    page = ui.plain(lv.obj(root))
    page.set_size(W, H)
    page.set_style_text_font(_font(short, 20), 0)
    page.set_style_pad_hor(side, 0)
    page.set_style_pad_ver(pad, 0)
    page.set_style_pad_gap(pad, 0)
    page.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    page.add_flag(lv.obj.FLAG.SCROLLABLE)
    page.set_scroll_dir(lv.DIR.VER)

    for title, items in rows():
        card = _card(page, pad)
        _heading(card, title)
        for key, value in items:
            _row(card, key, value, pad)

    # The licences: each installed package's own, what the firmware was built
    # from, each package folder's notice, then what this repository's apps carry.
    card = _card(page, pad)
    _heading(card, "Licences and credits")
    for key, value in facts.installed_licences():
        _row(card, key, value, pad)
    for title, text in facts.firmware_notices():
        _text(card, title, ui.WHITE)
        _text(card, text, ui.MUTED)
    for title, text in facts.notices():
        _text(card, title, ui.WHITE)
        _text(card, text, ui.MUTED)
    for title, text in SECTIONS:
        _text(card, title, ui.WHITE)
        _text(card, text, ui.MUTED)
