# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Link page: how each Link mode on this device is set up.

A card for each Link mode (Doorbell, Baby monitor,
Walkie-talkie and the rest, `applibs.app.linkapps`): which side this device is,
the names the two sides go by, an address that skips the search, the port,
and what else that mode takes. Save keeps them, and the app reads them as it
opens.

Doorbell and Baby monitor have a listening side that keeps running with any
app open (`applibs.app.linklisten`). Their cards start with its switch, and a
Save while it runs starts it again with what was saved.
"""

import lvgl as lv

import applibs.app.services
from applibs.app import keys, linkapps
from applibs.ui import look as ui

from . import pages, services

#: The service that listens for each app, where it has one.
LISTENS = {"medialink_doorbell": "doorbell", "medialink_baby_monitor": "babymonitor"}


def _installed():
    """The configuration keys for the installed Link modes."""
    try:
        from applibs.app import boardshell as shell

        names = shell.launcher.names
    except (ImportError, AttributeError):
        return list(linkapps.APPS)
    if "link" in names:
        return list(linkapps.APPS)
    return [app for app in linkapps.APPS if app in names]


def _text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "%s:%d" % (value[0], value[1])
    return str(value)


def fields(scope, card, app):
    """Add *app*'s fields to *card*, with Save. Returns ``save()``, which
    keeps what the fields hold and says how it went."""
    now = linkapps.saved(app)
    shown = []  # (field dict, widget, row)
    sides = {}
    for f in linkapps.fields(app):
        r = pages.row(card)
        ui.label(r, f["label"], ui.small, ui.MUTED)
        if f["kind"] == "side":
            dd = lv.dropdown(r)
            choices = f["extra"]
            dd.set_options("\n".join(label for _, label in choices))
            for i, (value, _) in enumerate(choices):
                if value == now[f["key"]]:
                    dd.set_selected(i)
            dd.set_flex_grow(1)
            shown.append((f, dd, r))
            sides[f["key"]] = (dd, choices)
            continue
        field = lv.textarea(r)
        field.set_one_line(True)
        field.set_text(_text(now[f["key"]]))
        field.set_flex_grow(1)
        if f["kind"] == "password":
            field.set_password_mode(True)
        keys.attach(field)
        shown.append((f, field, r))
        if isinstance(f["extra"], str) and f["kind"] != "address":
            pages.note(card, f["extra"])

    def side():
        if "side" not in sides:
            return None
        dd, choices = sides["side"]
        return choices[dd.get_selected()][0]

    def show_side(e=None):
        # An address is only for the side that looks for the other.
        for f, w, r in shown:
            if f["kind"] == "address" and f["extra"]:
                if f["extra"] == side():
                    r.remove_flag(lv.obj.FLAG.HIDDEN)
                else:
                    r.add_flag(lv.obj.FLAG.HIDDEN)

    if "side" in sides:
        sides["side"][0].add_event_cb(show_side, lv.EVENT.VALUE_CHANGED, None)
    show_side()

    saved = pages.row(card)
    said = pages.note(saved, "An address is needed only where the network can't find the other side by name.")
    said.set_flex_grow(1)
    said.set_width(lv.SIZE_CONTENT)

    def save():
        changes = {}
        for f, w, _ in shown:
            if f["kind"] == "side":
                changes[f["key"]] = f["extra"][w.get_selected()][0]
            else:
                changes[f["key"]] = w.get_text()
        try:
            linkapps.save(app, changes)
        except (ValueError, OSError) as exc:
            said.set_text("Not saved: %s." % (exc,))
            return False
        keys.hide()
        listening = applibs.app.services.get(LISTENS.get(app, ""))
        if listening is not None:
            try:
                listening.restart()
            except Exception as exc:  # noqa: BLE001 - say why; the switch stays as it is
                said.set_text("Saved, but %s didn't start again: %s" % (listening.title, exc))
                return True
        said.set_text("Saved. %s uses it the next time it opens." % linkapps.title(app))
        return True

    ui.button(saved, "Save", save, color=ui.PANEL)
    for f, w, _ in shown:
        if f["kind"] != "side":
            w.add_event_cb(lambda e: save(), lv.EVENT.READY, None)
    return save


def listening_card(scope, parent, name):
    """A listening service's card: its switch, then its mode's fields."""
    card = services.service_card(scope, parent, name)
    for app, service in LISTENS.items():
        if service == name:
            pages.note(card, "%s's settings, on this device:" % linkapps.title(app))
            fields(scope, card, app)
    return card


for _name in LISTENS.values():
    services.card_for(_name)(listening_card)


def _plain():
    """The installed Link modes whose card isn't a listening service's."""
    listening = services.on_page("Link")
    return [app for app in _installed() if LISTENS.get(app) not in listening]


@pages.card("Link", has=lambda: bool(_plain()))
def link_cards(scope, parent):
    for app in _plain():
        card = pages.box(parent, linkapps.title(app))
        fields(scope, card, app)
