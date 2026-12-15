# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Stand-ins for a board's MIDI links chosen in Connections, and for its radio.

``install()`` puts them where FM Synth looks and returns this module:
``endpointkit.selected("midi.in")`` lists the links in ``chosen``, and
``midiports.endpoints.merged_in()`` reads them as one port, the way the
board's own links are read. `choose` picks one by name and hands back its
`Port`: ``send(message)`` queues a MIDI message, ``fail(error)`` stops the
link as a real one stops. ``from midiports import ble`` finds `ports`, which
keeps every port asked for in ``made``: an app that opens Bluetooth MIDI of
its own shows up there.
"""

import sys

#: Every port made, oldest first.
made = []
#: What the next `ports` call raises, once.
refuse = []


class Port:
    """One link: what a device sends to the board waits here to be read."""

    def __init__(self, name):
        self.name = name
        self.state = "connected"
        self.error = None
        self.closed = False
        self._msgs = []

    def send(self, message):
        self._msgs.append(bytes(message))

    def fail(self, error):
        self.error = error
        self.state = "stopped: %s" % (error,)

    def any(self):
        if self.error is not None:
            raise self.error
        return sum(len(m) for m in self._msgs)

    def read(self):
        data = b"".join(self._msgs)
        self._msgs = []
        return data

    def close(self):
        self.closed = True


#: Every Bluetooth MIDI port an app opened of its own, oldest first.
made = []
#: The links chosen for ``midi.in``, as endpoints.
chosen = []
#: Every merged port handed out, oldest first.
merged = []


class Endpoint:
    def __init__(self, label, provider):
        self.label = label
        self.provider = provider


class Merged:
    """``midiports.endpoints.merged_in()``: every chosen link, read as one."""

    provider = "board-links"

    def __init__(self):
        self.closed = False

    def any(self):
        return sum(ep.port.any() for ep in chosen)

    def read(self):
        return b"".join(ep.port.read() for ep in chosen)

    def close(self):
        self.closed = True


class endpoints:
    """``midiports.endpoints``."""

    registered = [0]

    @staticmethod
    def register(registry=None):
        endpoints.registered[0] += 1

    @staticmethod
    def merged_in():
        port = Merged()
        merged.append(port)
        return port


class endpointkit:
    """``endpointkit``: what's chosen for a kind."""

    @staticmethod
    def selection(kind):
        return []

    @staticmethod
    def selected(kind):
        return list(chosen) if kind == "midi.in" else []


def choose(*labels):
    """Choose the links called *labels* for ``midi.in`` (none lets them go);
    returns their ports."""
    del chosen[:]
    for label in labels:
        ep = Endpoint(label, Merged.provider)
        ep.port = Port(label)
        chosen.append(ep)
    return [ep.port for ep in chosen]


def ports(name=None, **options):
    port = Port(name)
    made.append(port)
    return port, port


def install():
    """Make ``endpointkit``, ``from midiports import endpoints`` and ``from
    midiports import ble`` find these; return this module."""
    this = sys.modules[__name__]
    try:
        import midiports
    except ImportError:

        class midiports:  # MicroPython can't make a module; a class holds a name as well
            pass

        sys.modules["midiports"] = midiports
    midiports.ble = this
    midiports.endpoints = endpoints
    sys.modules["midiports.ble"] = this
    sys.modules["midiports.endpoints"] = endpoints
    sys.modules["endpointkit"] = endpointkit
    del made[:]
    del chosen[:]
    del merged[:]
    return this
