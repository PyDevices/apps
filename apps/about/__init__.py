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

from appkit import assets, shell
from touchkit import net, ui

from ..info import stats
from . import facts
from .credits import SECTIONS

#: The Montserrat sizes LVGL builds, and those of the fonts in fonts/ (tools/make_fonts.py).
_SIZES = (14, 16, 24, 32, 40)
#: Milliseconds between two steps of filling in the page, so a tap or a drag is heard between them.
STEP_MS = 10

_HERE = __file__.replace("\\", "/").rsplit("/", 1)[0]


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
    """The largest Montserrat this firmware has at or below *short* / *share*, or its smallest,
    with the accented letters of Latin-1 from fonts/ in front of it.

    LVGL's own Montserrat stops at ASCII. The file's font has only the letters
    past it and hands the rest to the built-in one, so a name like Zoltán
    Vörös draws. The caller frees it with ``lv.binfont_destroy`` once
    nothing draws with it.
    """
    limit = short // share
    best = None
    for size in _SIZES:
        if getattr(lv, "font_montserrat_%d" % size, None) is not None and (best is None or size <= limit):
            best = size
    if best is None:  # a firmware with none of these sizes: ASCII only
        return lv.font_get_default()
    data = assets.read("%s/fonts/latin1_%d.bin" % (_HERE, best), binary=True)
    font = lv.binfont_create_from_buffer(data, len(data))
    if font is None:
        raise OSError("About couldn't load fonts/latin1_%d.bin" % best)
    font.fallback = getattr(lv, "font_montserrat_%d" % best)
    return font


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
    return k, v


def _text(card, text, color):
    t = ui.label(card, facts.reflow(text), None, color)
    t.set_width(lv.pct(100))
    t.set_long_mode(lv.label.LONG_MODE.WRAP)
    return t


def _cards(page, pad, cards):
    for title, items in cards:
        if items:
            card = _card(page, pad)
            _heading(card, title)
            _rows(card, items, pad)


def _rows(card, items, pad):
    """Add *items* to *card*, which stays hidden while it has none."""
    for key, value in items:
        _row(card, key, value, pad)
    if card.get_child_count() > 1:  # more than its heading
        card.remove_flag(lv.obj.FLAG.HIDDEN)
    else:
        card.add_flag(lv.obj.FLAG.HIDDEN)


class _Packages:
    """The Packages card, kept sorted as versions found later come in.

    A board can have seventy packages, so the card is two labels, the names
    and the versions, one line each, rather than a row of three objects for
    each: on an ESP32-S3 the rows took most of a second to make.
    """

    def __init__(self, page, pad, known):
        self.card = _card(page, pad)
        _heading(self.card, "Packages")
        self.names, self.versions = _row(self.card, "", "", pad)
        for label in (self.names, self.versions):
            label.set_style_text_line_space(pad // 2, 0)  # spaced as the other cards' rows
        self.found = dict(known)
        self._show()

    def add(self, name, version):
        self.found[name] = version
        self._show()

    def _show(self):
        found = sorted(self.found.items(), key=lambda r: r[0].lower())
        self.names.set_text("\n".join(n for n, _ in found))
        self.versions.set_text("\n".join(v for _, v in found))
        if found:
            self.card.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.card.add_flag(lv.obj.FLAG.HIDDEN)


def _steps(memory, packages, licences, known, pad):
    """What fills in the page after it is drawn, one short step each.

    Free storage, the firmware's notices, then each folder on the board, which
    may add a package's version and its licence, then this repository's credits.
    """
    yield lambda: _rows(memory, facts.storage_rows(), pad)
    for title, text in facts.firmware_notices():
        yield lambda t=title, x=text: _notice(licences, t, x)
    for root, name, is_lib in facts.folders():
        yield lambda r=root, n=name, lib=is_lib: _folder(packages, licences, known, r, n, lib)
    for title, text in SECTIONS:
        yield lambda t=title, x=text: _notice(licences, t, x)


def _notice(card, title, text):
    _text(card, title, ui.WHITE)
    _text(card, text, ui.MUTED)


def _folder(packages, licences, known, root, name, is_lib):
    version, notice = facts.folder_facts(root, name, is_lib, known)
    if version:
        known[name] = version
        packages.add(name, version)
    if notice:
        _notice(licences, name, notice)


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
    font = _font(short, 20)
    page.set_style_text_font(font, 0)
    page.set_style_pad_hor(side, 0)
    page.set_style_pad_ver(pad, 0)
    page.set_style_pad_gap(pad, 0)
    page.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    page.add_flag(lv.obj.FLAG.SCROLLABLE)
    page.set_scroll_dir(lv.DIR.VER)
    if font is not lv.font_get_default():

        @scope.on_close
        def free_font():
            page.delete()  # nothing may draw with the font once it's gone
            lv.binfont_destroy(font)

    # What the board can say at once goes on the first screen. Looking in each
    # folder on the board takes a while (importing a package to read its
    # version, opening its licence), so that comes after, a folder at a time.
    s = stats()
    on_board = facts.on_board()
    known = facts.known_packages() if on_board else dict(facts.packages())
    _cards(page, pad, (("Board", facts.board_rows(s, net.hostname())), ("Firmware", facts.firmware_rows(s))))
    packages = _Packages(page, pad, known)
    memory = _card(page, pad)
    _heading(memory, "Memory and storage")
    _rows(memory, facts.memory_rows(storage=False), pad)
    _cards(page, pad, (("Network", facts.network_rows(s.get("ip"))),))

    # The licences: each installed package's own, what the firmware was built
    # from, each package folder's notice, then what this repository's apps carry.
    licences = _card(page, pad)
    _heading(licences, "Licences and credits")
    for key, value in facts.installed_licences():
        _row(licences, key, value, pad)

    # Draw this much now, so the steps add to a page already showing rather
    # than hold back the first screen.
    lv.refr_now(None)
    steps = _steps(memory, packages, licences, known, pad)

    def step(timer):
        for fill in steps:
            fill()
            scope.after(STEP_MS, step)
            return

    scope.after(STEP_MS, step)
