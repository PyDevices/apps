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
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.setting import SettingRow
from applibs.ui.textfield import TextField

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
    stacked = is_round()
    for f in linkapps.fields(app):
        if f["kind"] == "side":
            if stacked:
                pages.note(card, f["label"])
            side_row = SettingRow(card, "" if stacked else f["label"], "dropdown", now[f["key"]], options=f["extra"], font=ui.small,
                                  on_change=lambda v: show_side())
            side_row.row.set_height(lv.SIZE_CONTENT)
            if side_row.name is not None:
                side_row.name.set_style_text_color(ui.MUTED, 0)
            side_row.control.set_flex_grow(1)
            sides[f["key"]] = side_row
            shown.append((f, side_row, side_row.row))
            continue
        r = pages.row(card)
        if stacked:
            r.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        ui.label(r, f["label"], ui.small, ui.MUTED)
        field = TextField(r, text=_text(now[f["key"]]), password=f["kind"] == "password")
        if not stacked:
            field.row.set_flex_grow(1)
        shown.append((f, field, r))
        if isinstance(f["extra"], str) and f["kind"] != "address":
            pages.note(card, f["extra"])

    def side():
        if "side" not in sides:
            return None
        return sides["side"].value

    def show_side(e=None):
        # An address is only for the side that looks for the other.
        for f, w, r in shown:
            if f["kind"] == "address" and f["extra"]:
                if f["extra"] == side():
                    r.remove_flag(lv.obj.FLAG.HIDDEN)
                else:
                    r.add_flag(lv.obj.FLAG.HIDDEN)

    show_side()

    saved = pages.row(card)
    said = pages.note(saved, "An address is needed only where the network can't find the other side by name.")
    said.set_flex_grow(1)
    said.set_width(lv.SIZE_CONTENT)

    def save():
        changes = {}
        for f, w, _ in shown:
            if f["kind"] == "side":
                changes[f["key"]] = w.value
            else:
                changes[f["key"]] = w.text()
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
            w.field.add_event_cb(lambda e: save(), lv.EVENT.READY, None)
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
