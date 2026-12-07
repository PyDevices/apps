# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' pages, and the cards each one holds.

Settings shows a list of pages (Device, Network, Bluetooth and the rest) and
the page you pick. A page is only listed when one of its cards is there on
this device. A card is a function of ``(scope, parent)`` that adds one card
to *parent*, registered on its page::

    from . import pages

    @pages.card("Sound", has=lambda: synth is not None)
    def synth_card(scope, parent):
        card = pages.box(parent, "Synth")
        ...

A page's cards show in the order they were registered. *has* says whether
the card is there on this device; a card without it always is.
"""

import lvgl as lv

from touchkit import ui

#: Every page, in the order the list shows them: its title and its icon, a
#: Material Symbols name.
PAGES = (
    ("Device", "smartphone"),
    ("Network", "wifi"),
    ("Bluetooth", "bluetooth"),
    ("Sound", "volume_up"),
    ("Second screen", "cast"),
    ("Storage", "sd_card"),
    ("USB", "usb"),
    ("Assistants", "smart_toy"),
)

GAP = 12
CARD = 0x121826  # Home's card colour

_cards = {}


def card(page, has=None):
    """Register the decorated function as a card on *page*, one of `PAGES`'
    titles. *has* is a function that says whether this device has it."""
    if page not in [p[0] for p in PAGES]:
        raise ValueError("no Settings page %r: the pages are %s" % (page, ", ".join(p[0] for p in PAGES)))

    def register(fn):
        _cards.setdefault(page, []).append((fn, has))
        return fn

    return register


def cards(page):
    """The card functions of *page* this device has, in their order."""
    return [fn for fn, has in _cards.get(page, ()) if has is None or has()]


def pages():
    """``(title, icon)`` of each page this device has a card on, in order."""
    return [p for p in PAGES if cards(p[0])]


def icon(page):
    """The icon name of *page*."""
    for title, name in PAGES:
        if title == page:
            return name
    raise ValueError("no Settings page %r" % (page,))


def box(parent, title):
    """A card on a page, with *title* at its top. Returns the card."""
    c = ui.plain(lv.obj(parent))
    c.set_size(lv.pct(100), lv.SIZE_CONTENT)
    c.set_style_bg_color(lv.color_hex(CARD), 0)
    c.set_style_bg_opa(lv.OPA.COVER, 0)
    c.set_style_radius(12, 0)
    c.set_style_pad_all(GAP, 0)
    c.set_style_pad_row(8, 0)
    c.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    ui.label(c, title, ui.font, ui.WHITE)
    return c


def row(parent):
    """A row across a card, its items centred and spaced. Returns it."""
    r = ui.plain(lv.obj(parent))
    r.set_size(lv.pct(100), lv.SIZE_CONTENT)
    r.set_flex_flow(lv.FLEX_FLOW.ROW)
    r.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    r.set_style_pad_column(GAP, 0)
    return r


def note(parent, text):
    """A small, wrapping line of muted text: what a setting does, or what happened."""
    said = ui.label(parent, text, ui.small, ui.MUTED)
    said.set_width(lv.pct(100))
    said.set_long_mode(lv.label.LONG_MODE.WRAP)
    return said
