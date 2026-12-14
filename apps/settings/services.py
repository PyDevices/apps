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
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.setting import SettingRow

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


def _switch(parent, on, text, change):
    row = SettingRow(parent, "", "switch", on, on_change=change, subtitle=text)
    row.control.move_to_index(0)
    return row


def service_card(scope, parent, name):
    """The card for the service *name*: its switch, its options' switches,
    its choices' lists, and why it didn't start, when it didn't. Returns the card."""
    svc = applibs.app.services
    cls = svc.service_class(name)
    card = pages.box(parent, cls.title)
    now = svc.settings(name)
    def turned(on):
        try:
            if on and not svc.ready():
                launcher = getattr(scope, "launcher", None)
                svc.boot(getattr(launcher, "app", None) or scope)
            svc.enable(name, on)
        except Exception as exc:  # noqa: BLE001 - say why; it stays off
            main.set(False)
            said.set_text(str(exc))
            said.remove_flag(lv.obj.FLAG.HIDDEN)
            return
        said.add_flag(lv.obj.FLAG.HIDDEN)

    main = _switch(card, now.get("on"), cls.about, turned)
    said = pages.note(card, "")
    said.add_flag(lv.obj.FLAG.HIDDEN)
    shown = [("on", main)]

    for key, text in cls.options:
        row = _switch(card, now.get(key), text, lambda on, key=key: svc.set_setting(name, key, on))
        shown.append((key, row))

    for key, text, values in getattr(cls, "choices", ()):
        if is_round():
            pages.note(card, text)
        row = SettingRow(card, "" if is_round() else text, "dropdown", now.get(key), options=values, font=ui.small,
                         on_change=lambda value, key=key: svc.set_setting(name, key, value))
        row.row.set_height(lv.SIZE_CONTENT)
        if row.name is not None:
            row.name.set_style_text_color(ui.MUTED, 0)
        shown.append((key, row))

    def follow(changed):
        # A service can change its own settings as it starts.
        if changed == name:
            current = svc.settings(name)
            for key, row in shown:
                row.set(current.get(key))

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
