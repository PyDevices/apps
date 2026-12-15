# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Switch the pedals from a MIDI foot controller.

Each of the board's four pedals has a switch. Learn one with
`Switches.learn` and press it on the controller: whatever it sends, a
controller change, a note or a program change, is that pedal's switch from
then on. A press switches the pedal on or off. Until you learn any, the
switches are program changes 0 to 3 on channel 1, which is what many
four-switch controllers send out of the box.

A switch that sends a controller change works either way a controller sets
it: momentary (127 down, 0 up on every press) or latching (127 on one press,
0 on the next). A value that comes back down within `RELEASE_MS` of going up
is a foot coming up, and is ignored; anything else is a press.

`open_input` finds the MIDI input: the one named, else the ones chosen in the
device picker, else every input the computer, the board's USB host or the
browser has.
"""

import json
import os
import sys

try:
    from time import ticks_diff, ticks_ms
except ImportError:  # CPython
    from time import monotonic

    def ticks_ms():
        return int(monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b

SLOTS = 4
#: A controller value that drops back within this long is a release.
RELEASE_MS = 600

CC = "cc"
NOTE = "note"
PC = "pc"

BROWSERS = ("webassembly", "emscripten")

#: The switches before any are learned: program changes 0 to 3, channel 1.
DEFAULT = [[PC, 0, i] for i in range(SLOTS)]


def messages(data):
    """``(status, data1, data2)`` for each channel message in ``data``;
    system messages (clock, SysEx) and stray data bytes are skipped."""
    i = 0
    n = len(data)
    while i < n:
        status = data[i]
        if status < 0x80:
            i += 1
            continue
        if status >= 0xF0:
            if status == 0xF0:
                while i < n and data[i] != 0xF7:
                    i += 1
            elif status in (0xF1, 0xF3):
                i += 1
            elif status == 0xF2:
                i += 2
            i += 1
            continue
        size = 2 if (status & 0xE0) == 0xC0 else 3
        if i + size > n:
            return
        yield status, data[i + 1], data[i + 2] if size == 3 else 0
        i += size


def read(status, d1, d2):
    """``(msg, value)``: the switch a message is from, as a slot stores it,
    and its value (127 for a program change, 0 for a note off). ``msg`` is
    None for anything a switch doesn't send."""
    kind = status & 0xF0
    ch = status & 0x0F
    if kind == 0xB0:
        return [CC, ch, d1], d2
    if kind == 0x90:
        return [NOTE, ch, d1], d2
    if kind == 0x80:
        return [NOTE, ch, d1], 0
    if kind == 0xC0:
        return [PC, ch, d1], 127
    return None, None


def describe(msg):
    """``"CC 20 ch 1"``, ``"Note 36 ch 10"``, ``"PC 3 ch 1"``, or ``"-"``."""
    if not msg:
        return "-"
    kind, ch, num = msg
    return "%s %d ch %d" % ({CC: "CC", NOTE: "Note", PC: "PC"}.get(kind, kind), num, ch + 1)


class Switches:
    """Four learned switches, one per pedal.

    Args:
        on_press: ``on_press(slot)`` when the switch for pedal *slot* is
            pressed.
        on_learn: ``on_learn(slot, msg)`` when a switch is learned, and
            ``on_learn(next_slot, None)`` when learning moves on.
        path: the file the map is kept in, or None not to keep it.
    """

    def __init__(self, on_press=None, on_learn=None, path=None):
        self.on_press = on_press
        self.on_learn = on_learn
        self.path = path
        self.slots = [list(m) if m else None for m in DEFAULT]
        #: The slot waiting for a switch, or None.
        self.learning = None
        #: Learning walks on to the next slot until this one is learned.
        self._learn_to = None
        #: The last message read, as `describe` says it.
        self.last = ""
        self._up_at = [None] * SLOTS
        self._buf = bytearray(64)
        self.load()

    # -- the map -----------------------------------------------------------------

    def load(self):
        if self.path is None:
            return
        try:
            with open(self.path) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        kept = saved.get("switches", [])[:SLOTS]
        kept += [None] * (SLOTS - len(kept))
        self.slots = [list(msg) if msg else None for msg in kept]

    def save(self):
        if self.path is None:
            return
        try:
            with open(self.path, "w") as f:
                json.dump({"switches": self.slots}, f)
        except OSError as e:
            print("stompbox: couldn't keep the MIDI switches:", e)

    def learn(self, first=0, last=SLOTS - 1):
        """Learn the switches for pedals *first* to *last*, one press each,
        in order. ``learn(None)`` stops."""
        if first is None:
            self.learning = self._learn_to = None
            return
        self.learning = first
        self._learn_to = last
        if self.on_learn is not None:
            self.on_learn(first, None)

    def learned(self):
        return sum(1 for s in self.slots if s)

    # -- what arrives -------------------------------------------------------------

    def read_port(self, port):
        """Everything waiting on a midiports input; how many bytes."""
        got = 0
        buf = self._buf
        while port.any():
            n = port.readinto(buf)
            if not n:
                break
            got += n
            self.feed(memoryview(buf)[:n])
        return got

    def feed(self, data, now=None):
        for status, d1, d2 in messages(data):
            self.handle(status, d1, d2, now)

    def handle(self, status, d1, d2, now=None):
        """Act on one message. Returns the slot it pressed or learned, or None."""
        msg, value = read(status, d1, d2)
        if msg is None:
            return None
        self.last = describe(msg)
        now = ticks_ms() if now is None else now
        if self.learning is not None:
            if value < 64:
                return None  # a foot coming up from before
            return self._learn(msg, now)
        for i, s in enumerate(self.slots):
            if s == msg:
                if self._is_press(i, msg, value, now):
                    if self.on_press is not None:
                        self.on_press(i)
                    return i
                return None
        return None

    def _is_press(self, i, msg, value, now):
        if msg[0] == PC:
            return True
        if value >= 64:
            self._up_at[i] = now
            return True
        up = self._up_at[i]
        self._up_at[i] = None
        if msg[0] == NOTE:
            return False  # a note off is always the foot coming up
        # A controller back down soon after going up is a momentary switch
        # released; long after, a latching switch pressed again.
        return up is None or ticks_diff(now, up) > RELEASE_MS

    def _learn(self, msg, now):
        i = self.learning
        for j in range(SLOTS):
            if j != i and self.slots[j] == msg:  # one switch, one pedal
                self.slots[j] = None
        self.slots[i] = msg
        self._up_at[i] = now
        if self.on_learn is not None:
            self.on_learn(i, msg)
        if self._learn_to is not None and i < self._learn_to:
            self.learning = i + 1
            if self.on_learn is not None:
                self.on_learn(i + 1, None)
        else:
            self.learning = self._learn_to = None
            self.save()
        return i


def _getenv(name):
    fn = getattr(os, "getenv", None)
    return (fn(name) or None) if fn is not None else None


def open_input(spec=None):
    """``(ports, names)``: the MIDI inputs the switches come in on, or
    ``([], "")`` where there are none.

    *spec*, else ``$STOMPBOX_MIDI``, names one, as ``windows:NAME`` or
    ``linux:NAME`` (a computer's port whose name holds NAME) or ``usb_host``
    (every USB MIDI device on the board, where the board's USB host is the
    app's to start). Without one: the inputs chosen in the device picker,
    else every input there is. A board's Bluetooth MIDI is a link chosen in
    the picker: Stompbox opens none of its own, which would fight it for the
    radio.
    """
    spec = spec or _getenv("STOMPBOX_MIDI")
    if spec:
        return _named(spec)
    try:
        import endpointkit
        from midiports import endpoints

        port = endpoints.merged_in()
        mine = getattr(port, "providers", (port.provider,))
        chosen = [ep for ep in endpointkit.selected("midi.in") if ep.provider in mine]
        if chosen:
            return [port], " + ".join(ep.label for ep in chosen)
    except (ImportError, KeyError, AttributeError, OSError):
        pass
    return _every()


def _named(spec):
    kind, _, name = spec.partition(":")
    if kind in ("windows", "linux"):
        if kind == "windows":
            from midiports import windows as host
        else:
            from midiports import linux as host
        port, out = host.ports(name)
        if out is not None:
            out.close()
        if port is None:
            raise OSError("no MIDI input named %r" % (name,))
        return [port], name
    if kind == "usb_host":
        _start_host()
        from midiports import usb_host

        return list(usb_host.all_ports()), "USB MIDI"
    raise ValueError("STOMPBOX_MIDI is windows:NAME, linux:NAME or usb_host, not %r "
                     "(Bluetooth MIDI is chosen in Connections)" % (spec,))


def _start_host():
    """Start or join the board's USB host, or raise OSError. It raises where
    the host isn't the app's to start (`applibs.app.connections.usb_host_ours`;
    an ESP32-S2 or S3 shares its USB port with the REPL) and while a USB host
    is using the port."""
    from applibs.app import connections

    if not connections.usb_host_ours():
        raise OSError(connections.usb_host_status()
                      or "the USB host isn't Stompbox's to start here: choose it in Connections")
    if not connections.start_usb_host():
        raise OSError(connections.usb_host_status())


def _every():
    """Every MIDI input this machine has, opened."""
    if sys.platform in BROWSERS:
        try:
            from midiports import webmidi
        except ImportError:
            return [], ""
        return [webmidi.page_in()], "Web MIDI"
    if sys.platform.startswith("win") or sys.platform.startswith("linux"):
        if sys.platform.startswith("win"):
            from midiports import windows as host
        else:
            from midiports import linux as host
        import midiports

        ports, names = [], []
        for info in host.available():
            if info.direction not in (midiports.IN, midiports.INOUT):
                continue
            if "loopback" in info.name.lower():
                continue
            try:
                port, out = host.ports(info.name)
            except OSError:  # another program has it open
                continue
            if out is not None:
                out.close()
            if port is not None:
                ports.append(port)
                names.append(info.name)
        return ports, " + ".join(names)
    try:
        _start_host()
        from midiports import usb_host

        return list(usb_host.all_ports()), "USB MIDI"
    except (ImportError, OSError, IndexError):
        return [], ""
