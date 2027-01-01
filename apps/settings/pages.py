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

A page's cards show in the order they were registered, but for one
registered with ``first=True``, which goes to the top. *has* says whether
the card is there on this device; a card without it always is.

A `connections` card opens the picker for each kind it lists, with a live
summary of what's chosen. The board's USB and Bluetooth offer cards show
the same summaries for their own transport and open a single device page.
"""

import lvgl as lv

from applibs.ui import symbols
from applibs.ui import look as ui
from applibs.ui.setting import SettingRow

#: Every page, in the order the list shows them: its title and its icon, a
#: Material Symbols name.
PAGES = (
    ("Device", "smartphone"),
    ("Setup", "tune"),
    ("Network", "wifi"),
    ("Bluetooth", "bluetooth"),
    ("Sound", "volume_up"),
    ("Input devices", "keyboard"),
    ("Second screen", "cast"),
    ("Storage", "sd_card"),
    ("USB", "usb"),
    ("Assistants", "smart_toy"),
    ("Link", "cell_tower"),
)

GAP = 12

_cards = {}


#: Set by Settings while it's open: draws it again, in the look just chosen.
on_look = None


def card(page, has=None, first=False):
    """Register the decorated function as a card on *page*, one of `PAGES`'
    titles. *has* is a function that says whether this device has it. With
    *first*, it goes above the cards registered before it."""
    if page not in [p[0] for p in PAGES]:
        raise ValueError("no Settings page %r: the pages are %s" % (page, ", ".join(p[0] for p in PAGES)))

    def register(fn):
        listed = _cards.setdefault(page, [])
        listed.insert(0 if first else len(listed), (fn, has))
        return fn

    return register


def cards(page):
    """The card functions of *page* this device has, in their order."""
    return [fn for fn, has in _cards.get(page, ()) if has is None or has()]


def pages():
    """``(title, icon)`` of each page this device has a card on, in order."""
    return [p for p in PAGES if cards(p[0])]


def _registry():
    import endpointkit
    from applibs.app import connections as found

    found.register()  # once per device; the Shell's bar has usually done it
    return endpointkit.registry


def _has_auto():
    return getattr(_registry(), "auto", None) is not None


def _auto_switch(parent, registry, text, kinds):
    def enabled():
        return all(registry.auto(kind) for kind in kinds)

    def change(on):
        with registry.batch():
            for kind in kinds:
                registry.set_auto(kind, on)
        switch.set(enabled())

    switch = SettingRow(parent, "", "switch", enabled(), on_change=change, subtitle=text)


def connections(page, title, kinds, transports=None, first=False):
    """Register a card on *page*, called *title*, with a row for each of
    *kinds* this device has providers for: the kind's name and what's chosen,
    opening the picker at it. The card is there when any of them is; with
    *first*, it goes above the page's other cards.

    Args:
        transports (tuple): the board's own ways of being a device
            (``"usb"``, ``"bt"``, ``"ble"``, as `endpointkit.device.provider_name`
            takes them), to list only their providers of *kinds*; every
            provider's when None.
    """
    return _connections(page, title, kinds, transports, first=first)


def _connections(page, title, kinds, transports, first=False, target=None):
    """Register the card, with one button for a device target ``(id, title)``."""
    def only(kind):
        if transports is None:
            return None
        from endpointkit import device

        return tuple(device.provider_name(t, kind) for t in transports)

    def found(reg, kind):
        names = only(kind)
        return any(names is None or p.name in names for p in reg.providers(kind))

    def has():
        reg = _registry()
        if target is not None:
            if transports == ("usb",) and reg.find_device(target[0]) is None:
                return False
            # The picker also builds This board from legacy HID endpoints.
            return any(ep.provider.name in only(k) for k in kinds if found(reg, k) for ep in reg.endpoints(k))
        return any(found(reg, k) for k in kinds)

    @card(page, has, first)
    def show(scope, parent):
        from applibs.ui import picker

        reg = _registry()
        box_ = box(parent, title)
        words = None
        if target is not None:
            device_id, device_title = target
            words = _connection_row(box_, icon(page), device_title,
                                    lambda e: scope.launcher.shell.open_picker(device=device_id))
        said = {}
        for kind in kinds:
            if found(reg, kind):
                said[kind] = _kind_row(scope, box_, kind, only(kind)) if words is None else _summary_label(words)

        def changed(event, kind):
            if kind in said:
                text = picker.summary(reg, kind, only(kind))
                if target is not None:
                    text = "%s: %s" % (picker.title(kind), text)
                said[kind].set_text(text)

        for kind in said:
            changed(None, kind)
        reg.subscribe(None, changed)
        box_.add_event_cb(lambda e: reg.unsubscribe(changed), lv.EVENT.DELETE, None)
        return box_

    return show


def _kind_row(scope, parent, kind, only=None):
    """A row that opens the picker at *kind*, listing *only* those providers
    when it isn't None; returns its what's-chosen label."""
    from applibs.ui import picker

    words = _connection_row(parent, picker.icon(kind), picker.title(kind),
                            lambda e: scope.launcher.shell.open_picker(kind, only))
    return _summary_label(words)


def _connection_row(parent, icon_name, title, clicked):
    b = lv.button(parent)
    b.set_size(lv.pct(100), lv.SIZE_CONTENT)
    b.set_style_bg_color(ui.PANEL, 0)
    b.set_style_radius(8, 0)
    b.set_style_pad_all(8, 0)
    b.set_style_pad_column(GAP, 0)
    b.set_flex_flow(lv.FLEX_FLOW.ROW)
    b.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    symbols.image(b, icon_name, 24, ui.WHITE)
    words = ui.plain(lv.obj(b))
    words.set_height(lv.SIZE_CONTENT)
    words.set_flex_grow(1)
    words.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    words.remove_flag(lv.obj.FLAG.CLICKABLE)
    words.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
    ui.label(words, title, ui.font, ui.WHITE)
    symbols.image(b, "chevron_right", 24, ui.MUTED)
    b.add_event_cb(clicked, lv.EVENT.CLICKED, None)
    return words


def _summary_label(words):
    chosen = ui.label(words, "", ui.small, ui.MUTED)
    chosen.set_width(lv.pct(100))
    chosen.set_long_mode(lv.label.LONG_MODE.WRAP)
    return chosen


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
    c.set_style_bg_color(ui.CARD, 0)
    c.set_style_bg_opa(lv.OPA.COVER, 0)
    c.set_style_radius(12, 0)
    c.set_style_pad_all(GAP, 0)
    c.set_style_pad_row(8, 0)
    c.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    # A long title wraps on a narrow screen rather than running off the card.
    said = ui.label(c, title, ui.font, ui.WHITE)
    said.set_width(lv.pct(100))
    said.set_long_mode(lv.label.LONG_MODE.WRAP)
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
