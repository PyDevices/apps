# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings: what you can change about this device, a page for each part of it.

The pages are Device, Network, Bluetooth, Sound, Second screen, Storage, USB,
Assistants and Link, and only the ones this device has a setting on are listed.
On a narrow screen the list comes first and a page opens over it, with a
back button; on a wide one the list stays on the left and the page is on the
right. A device with one page opens on it. Another app can open Settings at
a page by its title: ``scope.switch("settings", at="Bluetooth")``.

Each page is a column of cards, and each card is a function registered on
its page in `pages`, in the module for that page (`device`, `network`,
`bluetooth`, `sound`, `storage`, `usb`, `assistants`, `link`). Another setting is
another card function there, or a new module imported below. What the device
connects to that is set here rather than in Connections (the network,
keyboards, storage, the board's USB roles, the assistant) is a
`pages.connections` card, which opens the picker at it.
What the device keeps running for every app, such as the Bluetooth speaker,
has a card on its own page from `services`.
"""

import icons
import lvgl as lv
from icons import lvgl as lvicons

from applibs.ui import look as ui

from . import pages
from . import device, network, bluetooth, services, sound, screen, storage, usb, assistants, link  # noqa: F401  each registers its cards
from . import hotspot  # noqa: F401  after services, so its card follows the Network page's own

#: A screen at least this wide shows the list and the page side by side.
WIDE = 600
#: The list's width on a wide screen.
LIST_W = 220
GAP = pages.GAP

#: The view on show, for a script or a test: its ``page`` and ``open(page)``.
view = None


def _icon(name):
    return name if icons.has(name) else "settings"


class View:
    """The list of pages and the page on show, filling *parent* (*w* by *h*),
    open at the page *at* when this device has it."""

    def __init__(self, scope, parent, w, h, at=None):
        self.scope = scope
        self.page = None
        self.wide = w >= WIDE
        self.titles = [p[0] for p in pages.pages()]
        self.rows = {}
        if self.wide:
            parent.set_flex_flow(lv.FLEX_FLOW.ROW)
            self.list = self._column(parent, LIST_W, h)
            self.list.set_style_bg_color(ui.PANEL, 0)
            self.list.set_style_bg_opa(lv.OPA.COVER, 0)
            self.body = self._column(parent, w - LIST_W, h)
        else:
            self.list = self._column(parent, w, h)
            self.body = self._column(parent, w, h)
            self.body.add_flag(lv.obj.FLAG.HIDDEN)
        for title in self.titles:
            self.rows[title] = self._row(title)
        if at in self.titles:
            self.open(at)
        elif self.wide or len(self.titles) == 1:
            if self.titles:
                self.open(self.titles[0])

    def _column(self, parent, w, h):
        col = ui.plain(lv.obj(parent))
        col.set_size(w, h)
        col.set_style_pad_all(GAP, 0)
        col.set_style_pad_gap(GAP, 0)
        col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        col.add_flag(lv.obj.FLAG.SCROLLABLE)
        col.set_scroll_dir(lv.DIR.VER)
        return col

    def _row(self, title):
        b = lv.button(self.list)
        b.set_size(lv.pct(100), 48)
        b.set_style_bg_color(ui.CARD, 0)
        b.set_style_radius(12, 0)
        b.set_flex_flow(lv.FLEX_FLOW.ROW)
        b.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        b.set_style_pad_column(GAP, 0)
        lvicons.image(b, _icon(pages.icon(title)), 24, ui.WHITE)
        ui.label(b, title, ui.font, ui.WHITE)
        b.add_event_cb(lambda e: self.open(title), lv.EVENT.CLICKED, None)
        return b

    def open(self, title):
        """Show the page *title*: beside the list on a wide screen, over it on a narrow one."""
        self.page = title
        self.body.clean()
        for name, b in self.rows.items():
            bg = ui.ACCENT if (self.wide and name == title) else ui.CARD
            b.set_style_bg_color(bg, 0)
            ink = ui.ink(bg) if bg is ui.ACCENT else ui.TEXT
            b.get_child(0).set_style_image_recolor(ink, 0)  # the page's icon
            b.get_child(1).set_style_text_color(ink, 0)
        if not self.wide:
            head = pages.row(self.body)
            if len(self.titles) > 1:
                back = lv.button(head)
                back.set_size(48, 40)
                back.set_style_bg_color(ui.KEY, 0)
                lvicons.image(back, "arrow_back", 24, ui.WHITE).center()
                back.add_event_cb(lambda e: self.back(), lv.EVENT.CLICKED, None)
            ui.label(head, title, ui.font, ui.WHITE)
            self.list.add_flag(lv.obj.FLAG.HIDDEN)
            self.body.remove_flag(lv.obj.FLAG.HIDDEN)
        for card in pages.cards(title):
            card(self.scope, self.body)
        self.body.scroll_to_y(0, False)

    def back(self):
        """Back to the list of pages, on a narrow screen."""
        if self.wide:
            return
        self.page = None
        self.body.clean()
        self.body.add_flag(lv.obj.FLAG.HIDDEN)
        self.list.remove_flag(lv.obj.FLAG.HIDDEN)


def main(scope):
    global view
    if device.boarddev is None:
        ui.missing(scope, "no boarddev here", "Settings saves through boarddev,\nwhich comes with OmniPython.")
        return
    W, H = scope.size
    root = scope.root
    root.set_style_bg_color(ui.BG, 0)
    root.set_style_bg_opa(lv.OPA.COVER, 0)
    frames = [_frame(root, W, H)]
    view = View(scope, frames[0], W, H, at=getattr(scope, "at", None))

    def restyle():
        # Settings chose a new look: draw Settings again in it, on the same page.
        global view
        at = view.page if view is not None else None
        root.set_style_bg_color(ui.BG, 0)
        frames.pop().delete()
        frames.append(_frame(root, W, H))
        view = View(scope, frames[0], W, H, at=at)

    pages.on_look = restyle
    scope.on_close(_forget)


def _frame(root, w, h):
    frame = ui.plain(lv.obj(root))
    frame.set_size(w, h)
    return frame


def _forget():
    global view
    view = None
    pages.on_look = None
