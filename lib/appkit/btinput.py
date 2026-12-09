# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Type on a Bluetooth keyboard, and point with a Bluetooth mouse.

A keyboard chosen under ``keys`` in the picker types into whatever text
field has the focus, the same as the keyboard on the screen, and the
on-screen keyboard closes the moment it does. A mouse chosen under
``pointer`` moves a pointer drawn over the screen, and its left button
taps. The Shell starts this for you on a board that registers ``bthid``
(`appkit.connections`); a script can too::

    import endpointkit
    import bthid
    from appkit.btinput import BtInput

    bthid.register()
    reading = BtInput(endpointkit.registry, look_ms=1000)

It reads only while a Bluetooth keyboard or mouse is chosen, so a board with
none spends nothing on it. A gamepad is the Gamepad app's to read
(``bthid.pad``).
"""

import bthid
import events
import keys as hidkeys
import lvgl as lv

from . import keys
from .pointer import Pointer

#: How often the chosen keyboards and mice are read, in ms.
READ_MS = 20

_CAPS_LOCK = 0x39
_LETTERS = (0x04, 0x1D)   # HID usages a to z
_SHIFT_LEFT = 0x02        # in a report's modifier byte
_SHIFT_BITS = 0x22        # left and right Shift


def hid_modifiers(mod):
    """A HID report's modifier byte for an ``events.Key``'s ``KMOD_*`` mask."""
    bits = 0
    for i, (mask, _key) in enumerate(hidkeys.HID_MODIFIERS):
        if mod & mask:
            bits |= 1 << i
    return bits


class BtInput:
    """Sends what the chosen Bluetooth keyboards type to `appkit.keys`, and
    moves a pointer with the chosen mice.

    Args:
        registry (endpointkit.Registry): where ``bthid`` registered its providers.
        read_ms (int): how often the devices are read.
        look_ms (int or None): how often to poll *registry* for devices that
            connected or went. None when something else polls it already,
            as the status bar does once a second.
    """

    def __init__(self, registry, read_ms=READ_MS, look_ms=None):
        self.registry = registry
        self.read_ms = read_ms
        #: Caps Lock is on: letters type capitals, and a held Shift gives lowercase.
        self.caps = False
        self.typed = 0
        #: The `appkit.pointer.Pointer` the mice move, made when the first one moves.
        self.pointer = None
        self._timer = None
        self._look = None
        # Kept: endpointkit unsubscribes by identity.
        self._listening = self._changed
        registry.subscribe("keys", self._listening)
        registry.subscribe("pointer", self._listening)
        if look_ms:
            self._look = lv.timer_create(lambda t: registry.poll(), look_ms, None)
        self.update()

    def in_use(self):
        """Whether a Bluetooth keyboard or mouse is chosen."""
        for link in bthid.links():
            if link.chosen.get("keys") or link.chosen.get("pointer"):
                return True
        return False

    def update(self):
        """Read while a keyboard or a mouse is chosen, and stop when none is."""
        busy = self.in_use()
        if busy and self._timer is None:
            self._timer = lv.timer_create(lambda t: self.read(), self.read_ms, None)
        elif not busy and self._timer is not None:
            self._timer.delete()
            self._timer = None
        if self.pointer is not None:
            self.pointer.show(any(link.chosen.get("pointer") for link in bthid.links()))

    def _changed(self, event, kind):
        self.update()

    def read(self):
        """Type what the keyboards sent, and move the pointer, since the last read."""
        for e in bthid.read("keys"):
            if e.type != events.KEYDOWN:
                continue
            usage = e.scancode
            if usage == _CAPS_LOCK:
                self.caps = not self.caps
                continue
            mod = hid_modifiers(e.mod)
            if self.caps and _LETTERS[0] <= usage <= _LETTERS[1]:
                mod = (mod & ~_SHIFT_BITS) | (0 if mod & _SHIFT_BITS else _SHIFT_LEFT)
            if keys.hid_key(usage, mod) is not None:
                self.typed += 1
        moves = bthid.read("pointer")
        if moves:
            self._point(moves)

    def _point(self, moves):
        if self.pointer is None:
            self.pointer = Pointer()
        for e in moves:
            t = e.type
            if t == events.MOUSEMOTION:
                self.pointer.move(e.rel[0], e.rel[1])
            elif (t == events.MOUSEBUTTONDOWN or t == events.MOUSEBUTTONUP) and e.button == 1:
                self.pointer.button(t == events.MOUSEBUTTONDOWN)

    def close(self):
        """Stop reading and stop following ``keys`` and ``pointer``."""
        self.registry.unsubscribe(self._listening)
        for t in (self._timer, self._look):
            if t is not None:
                t.delete()
        self._timer = self._look = None
        if self.pointer is not None:
            self.pointer.close()
            self.pointer = None
