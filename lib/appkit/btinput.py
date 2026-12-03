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

#: How often the chosen keyboards and mice are read, in ms.
READ_MS = 20
#: The pointer's size, in pixels.
POINTER_PX = 12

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
        self.pointer = None       # the LVGL pointer input, made for the first mouse
        self.cursor = None
        self.x = 0
        self.y = 0
        self.down = False
        self._pending = []        # button changes LVGL hasn't read yet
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
        if self.cursor is not None:
            pointing = any(link.chosen.get("pointer") for link in bthid.links())
            if pointing:
                self.cursor.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                self.cursor.add_flag(lv.obj.FLAG.HIDDEN)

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

    # -- the pointer ------------------------------------------------------------------

    def _make_pointer(self):
        disp = lv.display_get_default()
        self.width = disp.get_horizontal_resolution()
        self.height = disp.get_vertical_resolution()
        self.x, self.y = self.width // 2, self.height // 2
        cursor = lv.obj(lv.layer_sys())
        cursor.set_size(POINTER_PX, POINTER_PX)
        cursor.set_style_radius(lv.RADIUS_CIRCLE, 0)
        cursor.set_style_bg_color(lv.color_white(), 0)
        cursor.set_style_border_color(lv.color_black(), 0)
        cursor.set_style_border_width(2, 0)
        cursor.remove_flag(lv.obj.FLAG.CLICKABLE)
        cursor.remove_flag(lv.obj.FLAG.SCROLLABLE)
        # It outlives the app running when the mouse first moved.
        from . import scope

        scope.keep(cursor)
        indev = lv.indev_create()
        indev.set_type(lv.INDEV_TYPE.POINTER)
        indev.set_read_cb(self._read_pointer)
        indev.set_cursor(cursor)
        self.cursor = cursor
        self.pointer = indev

    def _point(self, moves):
        if self.pointer is None:
            self._make_pointer()
        for e in moves:
            t = e.type
            if t == events.MOUSEMOTION:
                self.x = max(0, min(self.width - 1, self.x + e.rel[0]))
                self.y = max(0, min(self.height - 1, self.y + e.rel[1]))
            elif (t == events.MOUSEBUTTONDOWN or t == events.MOUSEBUTTONUP) and e.button == 1:
                self._pending.append(t == events.MOUSEBUTTONDOWN)

    def _read_pointer(self, indev, data):
        # One button change a read: a quick click's press and release can
        # come in one report, and LVGL has to see the press to click.
        if self._pending:
            self.down = self._pending.pop(0)
            data.continue_reading = bool(self._pending)
        data.point.x = self.x
        data.point.y = self.y
        data.state = lv.INDEV_STATE.PRESSED if self.down else lv.INDEV_STATE.RELEASED

    def close(self):
        """Stop reading and stop following ``keys`` and ``pointer``."""
        self.registry.unsubscribe(self._listening)
        for t in (self._timer, self._look):
            if t is not None:
                t.delete()
        self._timer = self._look = None
        if self.pointer is not None:
            self.pointer.delete()
            self.pointer = None
        if self.cursor is not None:
            self.cursor.delete()
            self.cursor = None
