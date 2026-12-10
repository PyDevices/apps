# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' cards for the things the device keeps running for every app.

Each service in `applibs.app.services` that this device can run gets a card on
the page its ``page`` names (the Bluetooth speaker's is on Bluetooth): a
switch that turns it on, one for each of its options, and a list for each
of its choices (the second screen's mode). A device that can run none of a
page's services has no such card there. A service with more to choose than
that brings its own card (`card_for`): the synth's, on Sound, has its
SoundFont and memory lists.
"""

import lvgl as lv

import applibs.app.services
from applibs.ui import look as ui

from . import pages

#: The page a service goes on when its ``page`` isn't one of Settings'.
FALLBACK = "Device"
#: A service's own card function, ``(scope, parent, name)``, by its name;
#: the rest get `service_card`.
CARDS = {}


def _page(name):
    page = getattr(applibs.app.services.service_class(name), "page", FALLBACK)
    return page if page in [p[0] for p in pages.PAGES] else FALLBACK


def on_page(page):
    """The names of the services this device can run whose card is on *page*."""
    return [name for name in applibs.app.services.known() if _page(name) == page]


def card_for(name):
    """Register the decorated function as the card for the service *name*,
    in place of `service_card`, on the page its ``page`` names."""

    def register(fn):
        CARDS[name] = fn
        return fn

    return register


def _switch(parent, on, text):
    r = pages.row(parent)
    sw = lv.switch(r)
    sw.set_ext_click_area(8)
    if on:
        sw.add_state(lv.STATE.CHECKED)
    why = ui.label(r, text, ui.small, ui.MUTED)
    why.set_flex_grow(1)
    why.set_long_mode(lv.label.LONG_MODE.WRAP)
    return sw


def service_card(scope, parent, name):
    """The card for the service *name*: its switch, its options' switches,
    its choices' lists, and why it didn't start, when it didn't. Returns the card."""
    svc = applibs.app.services
    cls = svc.service_class(name)
    card = pages.box(parent, cls.title)
    now = svc.settings(name)
    main = _switch(card, now.get("on"), cls.about)
    said = pages.note(card, "")
    said.add_flag(lv.obj.FLAG.HIDDEN)  # only when it couldn't start

    def turned(e):
        on = main.has_state(lv.STATE.CHECKED)
        try:
            if on and not svc.ready():
                launcher = getattr(scope, "launcher", None)
                svc.boot(getattr(launcher, "app", None) or scope)
            svc.enable(name, on)
        except Exception as exc:  # noqa: BLE001 - say why; it stays off
            main.remove_state(lv.STATE.CHECKED)
            said.set_text(str(exc))
            said.remove_flag(lv.obj.FLAG.HIDDEN)
            return
        said.add_flag(lv.obj.FLAG.HIDDEN)

    main.add_event_cb(turned, lv.EVENT.VALUE_CHANGED, None)
    shown = [("on", main)]
    for key, text in cls.options:
        sw = _switch(card, now.get(key), text)
        shown.append((key, sw))

        def flipped(e, key=key, sw=sw):
            svc.set_setting(name, key, sw.has_state(lv.STATE.CHECKED))

        sw.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)

    picked = []
    for key, text, values in getattr(cls, "choices", ()):
        r = pages.row(card)
        what = ui.label(r, text, ui.small, ui.MUTED)
        what.set_flex_grow(1)
        dd = lv.dropdown(r)
        dd.set_options("\n".join(label for _, label in values))
        dd.set_width(lv.pct(45))
        picked.append((key, dd, values))

        def chose(e, key=key, dd=dd, values=values):
            svc.set_setting(name, key, values[dd.get_selected()][0])

        dd.add_event_cb(chose, lv.EVENT.VALUE_CHANGED, None)

    def show_choices(now):
        for key, dd, values in picked:
            for i, (value, _) in enumerate(values):
                if value == now.get(key):
                    dd.set_selected(i)

    show_choices(now)

    def follow(changed):
        # A service can change its own settings as it starts (the Bluetooth
        # speaker takes calls and texts from the app it replaced).
        if changed != name:
            return
        now = svc.settings(name)
        for key, sw in shown:
            if now.get(key):
                sw.add_state(lv.STATE.CHECKED)
            else:
                sw.remove_state(lv.STATE.CHECKED)
        show_choices(now)

    svc.subscribe(follow)
    card.add_event_cb(lambda e: svc.unsubscribe(follow), lv.EVENT.DELETE, None)
    return card


def _register(page):
    @pages.card(page, has=lambda: bool(on_page(page)))
    def cards(scope, parent):
        for name in on_page(page):
            CARDS.get(name, service_card)(scope, parent, name)

    return cards


for _title, _icon in pages.PAGES:
    _register(_title)
