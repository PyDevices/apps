# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Share a hotspot card, on the Network page, after its other cards.

Share a hotspot runs a Wi-Fi network of the board's own (`applibs.app.hotspot`).
The card has its switch, the name and password a phone or computer joins
with (the password hidden until Show), and Save. While it's on, the card says
where to find the board, how many have joined, and whether the board stayed
on its own network. Where the firmware can't run an access point, there's no
such card.
"""

import lvgl as lv

import applibs.app.services
from applibs.app import hotspot, keys
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.textfield import TextField

from . import pages, services


#: How often the hotspot card looks at who has joined, in milliseconds.
LOOK_MS = 2000


def hotspot_says(status):
    """What the hotspot card says about *status*, `applibs.app.hotspot`'s
    ``Hotspot.status()`` or None while it's off."""
    if not status or not status.get("on"):
        return "Off."
    joined = status.get("joined")
    said = "On. Phones and computers that join it reach the board at %s." % (status.get("address") or "192.168.4.1")
    if joined is not None:
        said += " %d joined." % joined
    if status.get("station"):
        said += " The board stays on %s too." % status["station"]
    else:
        said += " The board isn't on a Wi-Fi network of its own."
    return said


def _field(card, label, text, max_length, password=False):
    row = pages.row(card)
    stacked = is_round()
    if stacked:
        row.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    ui.label(row, label, ui.small, ui.MUTED)
    field = TextField(row, text=text, max_length=max_length, password=password)
    if not stacked:
        field.row.set_flex_grow(1)
    return field


@services.card_for("hotspot")
def hotspot_card(scope, parent, name):
    """The Share a hotspot card: the service's switch, then the name and
    password with Save, and what the hotspot is doing now."""
    card = services.service_card(scope, parent, name)
    import wifi_manager as wm

    info = hotspot.details()
    name_field = _field(card, "Name", info["name"], wm.HOTSPOT_NAME_MAX)
    password_field = _field(card, "Password", info["password"], wm.HOTSPOT_PASSWORD_MAX, password=True)
    saved = pages.row(card)
    said = pages.note(saved, "The name and password a phone or computer joins with.")
    said.set_flex_grow(1)
    said.set_width(lv.SIZE_CONTENT)

    def save():
        said.set_text(hotspot.keep(name_field.text(), password_field.text()))
        now = hotspot.details()
        name_field.set_text(now["name"])
        password_field.set_text(now["password"])
        keys.hide()

    ui.button(saved, "Save", save, color=ui.PANEL)
    for field in (name_field, password_field):
        field.field.add_event_cb(lambda e: save(), lv.EVENT.READY, None)
    doing = pages.note(card, "")

    def look(t=None):
        svc = applibs.app.services.get(name)
        doing.set_text(hotspot_says(svc.status() if svc is not None else None))

    look()
    timer = scope.every(LOOK_MS, look)
    card.add_event_cb(lambda e: timer.deinit(), lv.EVENT.DELETE, None)
    return card
