# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Bluetooth page: the devices this board is paired with, the
keyboards, mice and gamepads it uses, and what it is to a phone or computer.

Paired devices lists every phone, computer, speaker or keyboard the board
holds a Bluetooth pairing for, with Forget beside each. A forgotten device
has to pair again before it can connect. A phone playing through the
Bluetooth speaker shows by its name, the rest by their address. Bluetooth LE
pairings show their address with a Bluetooth LE label. Bluetooth LE input
devices are also listed when the HID connection needed no security bond.

Keyboards, mice and gamepads each open the picker's list of choices, including
a computer's own. Pair new device looks for Bluetooth input and audio devices.

What this board is to a phone or computer shows its Bluetooth keyboard,
mouse and gamepad choices and opens This board to change them. A board
without Bluetooth HID leaves out this card. The USB page has its own card.
"""

import lvgl as lv

from applibs.app import services
from applibs.ui import look as ui
from applibs.ui.notice import confirm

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


def _hid_peers():
    try:
        from endpointkit.providers import bthid
    except ImportError:
        return {}
    return {(link.prefix, bytes.fromhex(key)): dev.label()
            for link in bthid.links() for key, dev in link.devices.items() if dev.paired}


def paired():
    """Return ``(stack, address, title)`` for each paired device."""
    rows = []
    bt = _classic()
    if bt is not None:
        names = _names()
        # A radio that is off has nothing paired to list; any other error is the page's to show.
        for addr in (bt.paired() if bt.active() else ()):
            addr = bytes(addr)
            rows.append((CLASSIC, addr, names.get(addr) or address(addr)))
    sec = _le()
    if sec is not None:
        for addr in sec.bond_addresses():
            rows.append((LE, addr, "%s (Bluetooth LE)" % address(addr)))
    listed = {key for stack, key, _ in rows if stack == LE}
    for (transport, key), name in _hid_peers().items():
        if transport == "ble" and key not in listed:
            rows.append((LE, key, "%s (Bluetooth LE)" % name))
    return rows


def forget(stack, key):
    """Forget the pairing `paired` listed as *stack* and *key*.

    Raises:
        ValueError: a missing address or an unknown Bluetooth stack.
        OSError: no Bluetooth LE pairing store can forget this device.
    """
    if key is None:
        raise ValueError("forget one Bluetooth device at a time")
    transport = {CLASSIC: "bt", LE: "ble"}.get(stack)
    if transport is None:
        raise ValueError("no Bluetooth stack %r" % (stack,))
    remembered = (transport, key) in _hid_peers()
    if stack == CLASSIC:
        _classic().unpair(key)
    else:
        sec = _le()
        if sec is None:
            if not remembered:
                raise OSError("Bluetooth LE pairings are unavailable")
        elif not remembered or key in sec.bond_addresses():
            sec.forget(key)
    if remembered:
        # Registry.forget calls each input provider so its remembered peer
        # and any service choices are removed together.
        local = "".join("%02x" % b for b in key)
        pages._registry().forget("%s:%s" % (transport, local))


def _has():
    return _classic() is not None or _le() is not None or bool(_hid_peers())


class PairedCard:
    """The paired devices card on *parent*: each device with Forget, which
    asks first, kept up to date while it's on show."""

    def __init__(self, scope, parent):
        self.scope = scope
        self.card = pages.box(parent, "Paired devices")
        self.shown = None
        self.asking = None  # the question, while it's open
        self.read_error = None
        self.fill()
        self.timer = scope.every(LOOK_MS, self.look)
        self.card.add_event_cb(self._gone, lv.EVENT.DELETE, None)

    def look(self, t=None):
        """Show what's paired now, when it changed."""
        try:
            self.fill()
        except OSError as error:
            detail = str(error) or type(error).__name__
            message = "Can't read Bluetooth pairings: %s" % detail
            if self.read_error is None:
                self.read_error = pages.note(self.card, message)
            else:
                self.read_error.set_text(message)
        else:
            if self.read_error is not None:
                self.read_error.delete()
                self.read_error = None

    def fill(self):
        rows = paired()
        if rows == self.shown:
            return
        self.shown = rows
        self.read_error = None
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
        text = "It has to pair again before it can connect."
        self.asking = confirm("Forget %s?" % title, text, "Forget", lambda: self.answer(stack, key),
                              on_no=self.dismiss, parent=self.scope.root)

    def answer(self, stack, key):
        """Forget, as asked, and show what's left."""
        self.dismiss()
        forget(stack, key)
        self.fill()

    def dismiss(self):
        if self.asking is not None:
            self.asking.close()
            self.asking = None

    def _gone(self, e):
        self.timer.deinit()
        self.dismiss()


def _can_pair():
    from applibs.ui.picker import can_pair_bluetooth

    return can_pair_bluetooth(pages._registry())


@pages.card("Bluetooth", has=_can_pair, first=True)
def _pair_card(scope, parent):
    return pages._connection_row(parent, "bluetooth", "Pair new device",
                                 lambda e: scope.launcher.shell.open_picker().open_pairing())


@pages.card("Bluetooth", has=_has)
def paired_card(scope, parent):
    """The paired devices card. Returns it."""
    return PairedCard(scope, parent).card


pages.connections("Bluetooth", "Keyboards, mice and gamepads", ("keys", "pointer", "gamepad"))
pages._connections("Bluetooth", "What this board is to a phone or computer",
                   ("keys.out", "pointer.out", "gamepad.out"), ("bt", "ble"),
                   target=("bt:local", "This board"))
