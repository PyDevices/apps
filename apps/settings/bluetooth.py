# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Bluetooth page: the devices this board is paired with, the
keyboards, mice and gamepads it uses, and what it is to a phone or computer.

Paired devices lists every phone, computer, speaker or keyboard the board
holds a Bluetooth pairing for, with Forget beside each. A forgotten device
has to pair again before it can connect. A phone playing through the
Bluetooth speaker shows by its name, the rest by their address. Bluetooth LE
pairings (a BLE keyboard or controller) are one row with their count, and
their Forget forgets them all: the board keeps their keys, not their names.

Keyboards, mice and gamepads each open the picker's list for it, where a
Bluetooth one is paired and chosen, and a computer's own are listed beside
them.

What this board is to a phone or computer lists the board as a Bluetooth
keyboard, mouse and gamepad, each chosen in the picker's list for it. A
board without Bluetooth HID doesn't show it, and what the board is over USB
is on the USB page.
"""

import lvgl as lv

from applibs.app import services
from applibs.ui import look as ui

from . import pages

#: How often the list looks for a device paired or forgotten elsewhere, in
#: milliseconds: a phone pairing from its own settings shows while you look.
LOOK_MS = 2000
CLASSIC = "classic"
LE = "le"


def _classic():
    """The Bluetooth Classic radio, or None on a board without it."""
    try:
        import btclassic
    except ImportError:
        return None
    return btclassic.Bluetooth()


def _le():
    """bledev's pairings, or None on a board without Bluetooth LE."""
    try:
        import bluetooth  # noqa: F401  MicroPython's BLE: a desktop has none
        from bledev import security
    except ImportError:
        return None
    return security


def address(addr):
    """*addr*, 6 bytes, as ``"9C:5F:B0:56:67:1B"``."""
    return ":".join("%02X" % b for b in addr)


def _names():
    # The phone playing through the speaker says its name; nothing else does.
    speaker = services.get("btspeaker")
    sink = speaker.sink if speaker is not None else None
    if sink is None or sink.peer is None or not sink.peer_name:
        return {}
    return {bytes(sink.peer): sink.peer_name}


def paired():
    """What this board is paired with: ``(stack, key, title)`` for each
    Bluetooth Classic device (*key* its address) and, when there are any,
    one row for all the Bluetooth LE ones (*key* None)."""
    rows = []
    bt = _classic()
    if bt is not None:
        names = _names()
        for addr in bt.paired():
            addr = bytes(addr)
            rows.append((CLASSIC, addr, names.get(addr) or address(addr)))
    sec = _le()
    if sec is not None:
        n = sec.bonds()
        if n:
            rows.append((LE, None, "%d Bluetooth LE device%s" % (n, "" if n == 1 else "s")))
    return rows


def forget(stack, key):
    """Forget the pairing `paired` listed as *stack* and *key*.

    Raises:
        ValueError: a Bluetooth Classic row without its address, which would
            forget every device, or a stack that isn't one.
    """
    if stack == CLASSIC:
        if key is None:
            raise ValueError("forget one Bluetooth Classic device at a time")
        _classic().unpair(key)
    elif stack == LE:
        _le().forget()
    else:
        raise ValueError("no Bluetooth stack %r" % (stack,))


def _has():
    return _classic() is not None or _le() is not None


class PairedCard:
    """The paired devices card on *parent*: each device with Forget, which
    asks first, kept up to date while it's on show."""

    def __init__(self, scope, parent):
        self.scope = scope
        self.card = pages.box(parent, "Paired devices")
        self.shown = None
        self.asking = None  # the question, while it's open
        self.fill()
        self.timer = scope.every(LOOK_MS, self.look)
        self.card.add_event_cb(self._gone, lv.EVENT.DELETE, None)

    def look(self, t=None):
        """Show what's paired now, when it changed."""
        self.fill()

    def fill(self):
        rows = paired()
        if rows == self.shown:
            return
        self.shown = rows
        card = self.card
        while card.get_child_count() > 1:  # the title stays
            card.get_child(1).delete()
        if not rows:
            pages.note(card, "Nothing is paired. A phone or computer pairs from its own Bluetooth settings, "
                             "with the board's name.")
        for stack, key, title in rows:
            r = pages.row(card)
            what = ui.label(r, title, ui.font, ui.WHITE)
            what.set_flex_grow(1)
            what.set_long_mode(lv.label.LONG_MODE.WRAP)
            b = lv.button(r)
            b.set_style_bg_color(ui.KEY, 0)
            ui.label(b, "Forget", ui.small, ui.WHITE)
            b.add_event_cb(lambda e, row=(stack, key, title): self.ask(*row), lv.EVENT.CLICKED, None)

    def ask(self, stack, key, title):
        """Ask before forgetting *title*."""
        self.dismiss()
        box = lv.msgbox(self.scope.root)
        box.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        box.center()
        box.add_title("Forget %s?" % title)
        box.add_text("It has to pair again before it can connect." if stack == CLASSIC else
                     "Each has to pair again before it can connect.")
        go = box.add_footer_button("Forget")
        no = box.add_footer_button("Cancel")
        go.add_event_cb(lambda e: self.answer(stack, key), lv.EVENT.CLICKED, None)
        no.add_event_cb(lambda e: self.dismiss(), lv.EVENT.CLICKED, None)
        # Settings closing deletes it with the app, maybe before the card.
        box.add_event_cb(self._asked, lv.EVENT.DELETE, None)
        self.asking = box

    def answer(self, stack, key):
        """Forget, as asked, and show what's left."""
        self.dismiss()
        forget(stack, key)
        self.fill()

    def dismiss(self):
        if self.asking is not None:
            self.asking.delete()

    def _asked(self, e):
        self.asking = None

    def _gone(self, e):
        self.timer.deinit()
        self.dismiss()


@pages.card("Bluetooth", has=_has)
def paired_card(scope, parent):
    """The paired devices card. Returns it."""
    return PairedCard(scope, parent).card


pages.connections("Bluetooth", "Keyboards, mice and gamepads", ("keys", "pointer", "gamepad"))
pages.connections("Bluetooth", "What this board is to a phone or computer",
                  ("keys.out", "pointer.out", "gamepad.out"), ("bt", "ble"))
