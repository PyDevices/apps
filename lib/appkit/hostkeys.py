# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Type on a USB keyboard, and point with a USB mouse, on the board's host port.

A keyboard on the host port types into whatever text field has the focus,
the same as the keyboard on the screen, and the on-screen keyboard closes
the moment it does. A mouse moves a pointer drawn over the screen
(`appkit.pointer`), and its left button taps. The Shell starts this for you on a board whose host
port it registers (`appkit.connections.usb_host`); a script can too::

    import endpointkit
    from usb.host import endpoints
    from appkit.hostkeys import HostKeys

    endpoints.register()
    typing = HostKeys(endpointkit.registry, look_ms=1000)

The keyboards it reads are the ones in use for endpointkit's ``keys`` kind:
the ones chosen in the picker, or, while none is chosen, every keyboard
plugged in. Mice are the same under ``pointer``. It follows
`usb.host.endpoints` as they come and go, and reads only while one is in
use, so a board with none plugged in spends nothing on it.
"""

import errno

import lvgl as lv
import usb.core
from usb.host import endpoints as usb_endpoints
from usb.host import hid

from . import keys
from .pointer import Pointer

#: How often an open keyboard or mouse is read, in ms.
READ_MS = 20

_CAPS_LOCK = 0x39
_LETTERS = (0x04, 0x1D)   # HID usages a to z
_SHIFT_LEFT = 0x02        # in a report's modifier byte
_SHIFT_BITS = 0x22        # left and right Shift
_LED_CAPS = 0x02          # in an LED output report
_LEFT = 0x01              # the left button, in a mouse event's buttons

#: What `usb.host.hid` reads each kind it follows as.
_PROTOCOLS = {"keys": hid.KEYBOARD, "pointer": hid.MOUSE}

_ENODEV = getattr(errno, "ENODEV", 19)


class HostKeys:
    """Sends what the keyboards in use type to `appkit.keys`, and moves a
    pointer with the mice in use.

    Args:
        registry (endpointkit.Registry): where `usb.host.endpoints` registered
            its providers.
        read_ms (int): how often an open keyboard or mouse is read.
        look_ms (int or None): how often to poll *registry* for keyboards and
            mice plugged in or pulled out. None when something else polls it
            already, as the status bar does once a second.

    Raises:
        ValueError: a keyboard or mouse in use has no interface
            ``usb.host.hid`` can read.
        usb.core.USBError: a keyboard or mouse in use refused to start.
    """

    def __init__(self, registry, read_ms=READ_MS, look_ms=None):
        self.registry = registry
        self.read_ms = read_ms
        #: endpoint id -> the open ``usb.host.hid.Device``
        self.open = {}
        #: The `appkit.pointer.Pointer` the mice move, made when the first one opens.
        self.pointer = None
        # endpoint id -> the left button was held, for each open mouse
        self._left = {}
        # endpoint id -> the usb.core.Device that went away under it. It stays
        # listed until the next poll, and isn't opened again until then.
        self._gone = {}
        self._timer = None
        self._look = None
        #: Caps Lock is on: letters type capitals, and a held Shift gives lowercase.
        self.caps = False
        # Kept: endpointkit unsubscribes by identity.
        self._listening = self._changed
        registry.subscribe("keys", self._listening)
        registry.subscribe("pointer", self._listening)
        if look_ms:
            self._look = lv.timer_create(lambda t: registry.poll(), look_ms, None)
        self.update()

    def in_use(self, kind="keys"):
        """The *kind* endpoints on the host port to read (``keys`` or
        ``pointer``): the chosen ones, or every one plugged in while nothing
        is chosen."""
        reg = self.registry
        found = reg.selected(kind) if reg.selection(kind) else reg.endpoints(kind)
        return [ep for ep in found if usb_endpoints.device(ep) is not None]

    def update(self):
        """Open the keyboards and mice that came into use and close the ones that left."""
        want = {}
        for kind in _PROTOCOLS:
            for ep in self.in_use(kind):
                want[ep.id] = (ep, kind)
        self._forget_gone(want)
        for ep_id in list(self.open):
            got = want.get(ep_id)
            # A device of its own, until the host lists it again after a replug or a restart.
            if got is None or usb_endpoints.device(got[0]) is not self.open[ep_id].dev:
                self._close(ep_id)
        for ep_id, (ep, kind) in want.items():
            if ep_id in self.open or ep_id in self._gone:
                continue
            dev = usb_endpoints.device(ep)
            try:
                self.open[ep_id] = hid.Device(dev, _PROTOCOLS[kind], interface=usb_endpoints.interface(ep))
            except usb.core.USBError as e:
                if e.errno != _ENODEV:
                    raise
                self._gone[ep_id] = dev   # pulled out as it was opened
                continue
            if kind == "pointer":
                self._left[ep_id] = False
        self._fit_timer()

    def _forget_gone(self, want):
        """Let a keyboard that went away be opened again once the host has
        listed it again, as a new device, or dropped it."""
        for ep_id in list(self._gone):
            got = want.get(ep_id)
            if got is None or usb_endpoints.device(got[0]) is not self._gone[ep_id]:
                del self._gone[ep_id]

    def _fit_timer(self):
        if self._left and self.pointer is None:
            self.pointer = Pointer()
        if self.pointer is not None:
            self.pointer.show(bool(self._left))
        busy = self.open or self._gone
        if busy and self._timer is None:
            self._timer = lv.timer_create(lambda t: self.read(), self.read_ms, None)
        elif not busy and self._timer is not None:
            self._timer.delete()
            self._timer = None

    def _changed(self, event, kind):
        self.update()

    def read(self):
        """Type what each open keyboard sent, and move the pointer as each
        open mouse did, since the last read.

        A keyboard or mouse pulled out is closed. One that fails another way
        is closed too, and the error is raised.
        """
        if self._gone:
            self.update()
        for ep_id in list(self.open):
            dev = self.open[ep_id]
            try:
                while True:
                    ev = dev.read(-1)   # what has come in, without waiting
                    if ev is None:
                        break
                    if ev[0] == hid.MOUSE_EVENT:
                        self._mouse(ep_id, ev)
                    elif ev[0] == hid.KEY_DOWN:
                        if ev[1] == _CAPS_LOCK:
                            self._toggle_caps()
                            continue
                        mod = ev[2]
                        if self.caps and _LETTERS[0] <= ev[1] <= _LETTERS[1]:
                            mod = (mod & ~_SHIFT_BITS) | (0 if mod & _SHIFT_BITS else _SHIFT_LEFT)
                        keys.hid_key(ev[1], mod)
            except usb.core.USBError as e:
                self._gone[ep_id] = dev.dev
                self._close(ep_id)
                if e.errno != _ENODEV:
                    raise

    def _mouse(self, ep_id, ev):
        pointer = self.pointer
        pointer.move(ev[2], ev[3])
        left = bool(ev[1] & _LEFT)
        if left != self._left[ep_id]:
            self._left[ep_id] = left
            pointer.button(left)

    def _toggle_caps(self):
        """Caps Lock was pressed: flip it and light every open keyboard's LED."""
        self.caps = not self.caps
        for dev in self.open.values():
            try:
                dev.set_leds(_LED_CAPS if self.caps else 0)
            except usb.core.USBError:
                pass   # a keyboard that won't take an LED still types; a pulled one is found by read

    def _close(self, ep_id):
        dev = self.open.pop(ep_id)
        if self._left.pop(ep_id, False):
            self.pointer.button(False)   # let go of what a mouse pulled out mid-press held
        try:
            dev.close()
        except usb.core.USBError as e:
            if e.errno != _ENODEV:  # a keyboard pulled out has nothing to release
                raise
        finally:
            self._fit_timer()

    def close(self):
        """Stop reading: close every keyboard and mouse, take the pointer
        away, and stop following ``keys`` and ``pointer``."""
        self.registry.unsubscribe(self._listening)
        self._gone.clear()
        for ep_id in list(self.open):
            self._close(ep_id)
        for t in (self._timer, self._look):
            if t is not None:
                t.delete()
        self._timer = self._look = None
        if self.pointer is not None:
            self.pointer.close()
            self.pointer = None
