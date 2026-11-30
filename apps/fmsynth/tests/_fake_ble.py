# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A stand-in for ``midiports.ble``: no radio, and a link the script works.

``install()`` puts it where ``from midiports import ble`` finds it and
returns it. ``ports(name)`` then hands out a `Port` kept in ``made``:
``connect()`` and ``drop()`` change its state, ``send(message)`` queues a
MIDI message, and ``fail(error)`` stops the link as a real one stops. It
reads as the real port does: whole messages, one bigger than the buffer in
parts, and at close a note-off for every note left sounding.
"""

import sys

#: Every port made, oldest first.
made = []
#: What the next `ports` call raises, once.
refuse = []


class Port:
    def __init__(self, name):
        self.name = name
        self.state = "advertising"
        self.error = None
        self.closed = False
        self._msgs = []
        self._part = b""
        self._held = []

    def connect(self):
        self.state = "connected"

    def drop(self):
        self.state = "advertising"
        self._release()

    def send(self, message):
        message = bytes(message)
        if len(message) == 3 and message[0] & 0xF0 == 0x90 and message[2]:
            self._held.append(bytes((0x80 | (message[0] & 0x0F), message[1], 0)))
        elif len(message) == 3 and message[0] & 0xE0 == 0x80:
            off = bytes((0x80 | (message[0] & 0x0F), message[1], 0))
            if off in self._held:
                self._held.remove(off)
        self._msgs.append(message)

    def fail(self, error):
        self.error = error
        self.state = "stopped: %s" % (error,)
        self._release()

    def _release(self):
        self._msgs.extend(self._held)
        self._held = []

    def readinto(self, buf, nbytes=None):
        if not self._part and not self._msgs:
            if self.error is not None:
                raise self.error
            return None
        n = 0
        size = len(buf)
        while n < size:
            if not self._part:
                if not self._msgs or (n and len(self._msgs[0]) > size - n):
                    break
                self._part = self._msgs.pop(0)
            take = min(len(self._part), size - n)
            buf[n:n + take] = self._part[:take]
            self._part = self._part[take:]
            n += take
        return n or None

    def close(self):
        if not self.closed:
            self.closed = True
            self.state = "closed"
            self._release()


def ports(name=None):
    if refuse:
        raise refuse.pop(0)
    port = Port(name)
    made.append(port)
    return port, port


def install():
    """Make ``from midiports import ble`` find this module; return it."""
    this = sys.modules[__name__]
    try:
        import midiports
    except ImportError:

        class midiports:  # MicroPython can't make a module; a class holds a name as well
            pass

        sys.modules["midiports"] = midiports
    midiports.ble = this
    sys.modules["midiports.ble"] = this
    del made[:]
    del refuse[:]
    return this
