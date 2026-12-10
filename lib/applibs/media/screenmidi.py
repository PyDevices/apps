# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play an app's MIDI in from the board's own screen: "This board's screen" under MIDI in.

In Split (`applibs.ui.split`), the MIDI surface on the board's screen plays the
app on the second screen the way a keyboard plugged into the board would.
What it sends arrives on an input listed under MIDI in as "This board's
screen" (``screen:board``), chosen beside the device's other inputs while
the surface is up, so an app that reads ``midi.in`` hears it with no change.
It's never kept across a restart::

    from applibs.app import screenmidi

    out = screenmidi.open()           # listed and chosen
    out.write(b"\\x90\\x3c\\x64")     # middle C, into the app's MIDI in
    screenmidi.close()                # off the list again

It needs midiports and endpointkit; without them `open` returns None.
"""

try:
    import endpointkit
    import midiports
    from midiports import endpoints as midi_endpoints
except ImportError:  # no MIDI here: the surface has nowhere to play
    endpointkit = midiports = midi_endpoints = None

KIND = "midi.in"
#: The provider's name and the endpoint's local id: ``screen:board``.
NAME = "screen"
LOCAL_ID = "board"
ID = NAME + ":" + LOCAL_ID
LABEL = "This board's screen"
#: The most bytes waiting before the oldest are dropped, for an app that
#: stopped reading.
LIMIT = 1024


class _In(midiports.PortIn if midiports is not None else object):
    """"This board's screen" opened: it reads what the surface wrote."""

    def __init__(self, backend):
        midiports.PortIn.__init__(self)
        self._backend = backend

    def any(self):
        return len(self._backend.waiting)

    def readinto(self, buf, nbytes=None):
        waiting = self._backend.waiting
        n = min(len(buf) if nbytes is None else nbytes, len(waiting))
        if not n:
            return None
        buf[:n] = waiting[:n]
        self._backend.waiting = waiting[n:]  # MicroPython's bytearray can't del a slice
        return n

    def close(self):
        pass


class _Out(midiports.PortOut if midiports is not None else object):
    """What the surface writes to: the bytes wait for the input's reader."""

    def __init__(self, backend):
        self._backend = backend

    def write(self, buf, nbytes=None):
        n = len(buf) if nbytes is None else nbytes
        waiting = self._backend.waiting
        waiting.extend(bytes(buf[:n]))
        if len(waiting) > LIMIT:
            self._backend.waiting = waiting[len(waiting) - LIMIT :]
        return n

    def close(self):
        pass


class _Backend:
    """The midiports backend "This board's screen" is listed by: one input."""

    DIRECTIONS = ("in",)
    NAMES = {"in": NAME}
    LOCAL_IDS = True
    REMEMBER = False

    def __init__(self):
        self.waiting = bytearray()
        self.users = 0

    def available(self):
        return [midiports.PortInfo(LOCAL_ID, LABEL, midiports.IN)]

    def open_port(self, info):
        return _In(self)


_state = {"backend": None, "registry": None}


def open(registry=None):
    """List "This board's screen" under MIDI in and choose it beside the
    inputs chosen now. Returns the port to write to, or None where there's
    no midiports or endpointkit. Each `open` wants a `close`."""
    if midi_endpoints is None:
        return None
    backend = _state["backend"]
    if backend is None:
        registry = registry or endpointkit.registry
        backend = _Backend()
        midi_endpoints.add_backend(backend, registry)  # registering lists it
        _state["backend"], _state["registry"] = backend, registry
        chosen = registry.chosen(KIND)
        if ID not in chosen:
            registry.select(KIND, chosen + [ID], confirm=True)
    backend.users += 1
    return _Out(backend)


def close():
    """One user is done: the last takes it off the list and out of the choice."""
    backend = _state["backend"]
    if backend is None:
        return
    backend.users -= 1
    if backend.users > 0:
        return
    registry = _state["registry"]
    _state["backend"] = _state["registry"] = None
    chosen = registry.chosen(KIND)
    if ID in chosen:
        registry.select(KIND, [i for i in chosen if i != ID], confirm=True)
    midi_endpoints.remove_backend(backend, registry)


def is_open():
    """Whether "This board's screen" is listed now."""
    return _state["backend"] is not None
