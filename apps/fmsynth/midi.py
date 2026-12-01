# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""MIDI in: every keyboard the program can reach, read as one stream.

`Inputs` is adapted from Synth Station's ``midi.py`` (PyDevices/apps, MIT;
see NOTICE). On a board with a USB host port it reads every MIDI device
plugged into it; a board without one whose ``board_peripherals`` lists a
``usb_midi`` role becomes a USB MIDI device the computer plays. On Windows
and Linux it's every MIDI input port the computer has, and in a browser
every input the browser offers.

Bluetooth MIDI is one more input, on a board whose firmware has Bluetooth LE:
`Inputs.set_ble` makes the board a BLE-MIDI instrument, advertised under the
app's name, that a controller, a phone or a computer connects to, through
``midiports.ble``. It's off until the player turns it on, so nothing about
Bluetooth starts or takes memory before then.

`Parser` turns the bytes into calls on an object you pass: notes, controllers,
pitch bend and program changes, and each whole system exclusive message, so a
32-voice bank or a single voice sent from an editor arrives in one piece.
"""

import sys

#: What ``Inputs.why`` says when a computer has no MIDI input at all.
NO_INPUT = "no MIDI input on this computer"
#: The platforms that are a computer, with MIDI ports of their own.
DESKTOPS = ("win32", "linux", "darwin")
#: The platforms that are a browser page, whose MIDI inputs are Web MIDI's:
#: MicroPython's WebAssembly port and Pyodide.
BROWSERS = ("webassembly", "emscripten")
#: The most reads of one port in one poll.
READS_PER_POLL = 64
#: The longest system exclusive message kept: a 32-voice bank.
SYSEX_MAX = 4104
#: The name a board advertises its Bluetooth MIDI under.
BLE_NAME = "fmsynth"


def ble_available():
    """True on a board whose firmware has Bluetooth LE, as
    ``midiports.ble.available()`` says, without importing the port: that
    waits until the player turns it on. Starts nothing."""
    if sys.implementation.name not in ("micropython", "circuitpython"):
        return False
    if sys.platform in BROWSERS:
        return False
    for name in ("bluetooth", "_bleio"):
        try:
            __import__(name)
            return True
        except ImportError:
            pass
    return False


def _name(dev):
    """A USB device's product string, or its vid:pid when it has none."""
    try:
        product = dev.product
    except Exception:  # a device that won't answer a string request
        product = None
    return product or "%04x:%04x" % (dev.idVendor, dev.idProduct)


class Inputs:
    """The open MIDI inputs, read together.

    ``kind`` is ``"usb"``, ``"device"``, ``"desktop"``, ``"web"`` or None when there's nothing to
    open; ``why`` then says why in a sentence. ``names()`` lists the
    devices heard now.
    """

    def __init__(self):
        self.kind = None
        self.why = None
        self.ports = []
        self._desktop_names = []
        self._usb = False
        self._buf = bytearray(64)
        #: The Bluetooth MIDI input while it's on, and why it stopped if it did.
        self.ble = None
        self.ble_why = None

    # ---- opening --------------------------------------------------------------

    def open(self):
        """Open whatever this computer or board has. Never raises."""
        # A computer reads its own MIDI ports, even where a usb.core is
        # importable (PyUSB, or a desktop build that carries the package).
        if getattr(sys, "platform", "") in DESKTOPS:
            self._open_desktop()
            return self
        if getattr(sys, "platform", "") in BROWSERS:
            self._open_web()
            return self
        try:
            import usb.core

            running = usb.core.running  # PyUSB on a desktop has no host to start
        except (ImportError, AttributeError):
            running = None
        if running is not None:
            try:
                from midiports import usb_host
            except ImportError:
                self.why = "midiports isn't installed"
                return self
            try:
                # Take the host as it runs: a launcher that started it keeps
                # its speed and its devices. Only a host this app started is
                # its own to stop.
                self._usb = not running()
                port, out = usb_host.all_ports()
                if out is not None:
                    out.close()
            except Exception as e:
                self.why = "the USB host didn't start: %s" % (e,)
                return self
            self.ports = [port]
            self.kind = "usb"
            return self
        if self._open_device():
            return self
        self._open_desktop()
        return self

    def _open_device(self):
        """Make this board a USB MIDI device, where its board says it may
        (a ``usb_midi`` role): starting one re-enumerates the USB port."""
        try:
            import board_peripherals as bp
        except ImportError:
            return False
        if "usb_midi" not in getattr(bp, "PERIPHERALS", ()):
            return False
        try:
            port, _out = bp.usb_midi()
        except Exception as e:
            self.why = "the USB MIDI device didn't start: %s" % (e,)
            return True
        self.ports = [port]
        self.kind = "device"
        return True

    def _open_desktop(self):
        platform = getattr(sys, "platform", "")
        try:
            import midiports

            if platform.startswith("win"):
                from midiports import windows as backend
            elif platform.startswith("linux"):
                from midiports import linux as backend
            else:
                self.why = "no MIDI ports on this platform"
                return
        except ImportError:
            self.why = "midiports isn't installed"
            return
        try:
            found = [p for p in backend.available() if p.direction in (midiports.IN, midiports.INOUT)]
        except Exception as e:
            self.why = "couldn't list MIDI ports: %s" % (e,)
            return
        for info in found:
            try:
                midi_in, midi_out = backend.ports(info.name)
            except Exception:
                continue
            if midi_out is not None:
                midi_out.close()
            if midi_in is not None:
                self.ports.append(midi_in)
                self._desktop_names.append(info.name)
        if self.ports:
            self.kind = "desktop"
        else:
            self.why = NO_INPUT

    def _open_web(self):
        try:
            from midiports import webmidi
        except ImportError:
            self.why = "midiports isn't installed"
            return
        self.ports = [webmidi.page_in()]
        self.kind = "web"

    def set_ble(self, on, parser=None, name=BLE_NAME, accept=None):
        """Turn the Bluetooth MIDI input on or off. Turning it on starts
        advertising as *name*; an error starting it is raised. *accept* is
        asked about each device that connects, with its address, and one it
        refuses is dropped (see ``midiports.ble.ports``); a midiports too old
        to ask lets every device in. Turning it off hands
        *parser* a note-off for every note it left sounding."""
        if on and self.ble is None:
            from midiports import ble

            self.ble_why = None
            try:
                # The output stays unused: closing it closes the link.
                try:
                    self.ble, _out = ble.ports(name, accept=accept)
                except TypeError:
                    # A midiports older than accept= lets every device in.
                    self.ble, _out = ble.ports(name)
            except Exception as e:
                self.ble_why = str(e) or type(e).__name__
                raise
        elif not on and self.ble is not None:
            port = self.ble
            self.ble = None
            port.close()
            if parser is not None:
                buf = self._buf
                try:
                    for _ in range(READS_PER_POLL):
                        n = port.readinto(buf)
                        if not n:
                            break
                        parser.feed(buf, n)
                except Exception as e:  # the link had stopped: said, as in poll
                    self.ble_why = str(e) or type(e).__name__

    def ble_refused(self):
        """How many devices the Bluetooth MIDI input has turned away."""
        return getattr(self.ble, "refused", 0) if self.ble is not None else 0

    def ble_text(self):
        """What the Bluetooth MIDI input is doing, in a few letters for the
        readout: ``"BT"`` while something is connected, ``"BT?"`` while
        it waits for a connection, ``"BT ERR"`` when it stopped, or None
        while it's off."""
        port = self.ble
        if port is None:
            return "BT ERR" if self.ble_why else None
        return "BT" if port.state == "connected" else "BT?"

    # ---- reading --------------------------------------------------------------

    def names(self):
        """The devices heard now, as a list of strings."""
        if self.kind == "usb":
            found = [_name(d) for d in getattr(self.ports[0], "devices", ())]
        elif self.kind == "web":
            found = list(self.ports[0].names)
        elif self.kind == "device":
            found = ["USB MIDI"]
        else:
            found = list(self._desktop_names)
        if self.ble is not None and self.ble.state == "connected":
            found.append("Bluetooth")
        return found

    def poll(self, parser):
        """Feed everything waiting on every port to *parser*."""
        buf = self._buf
        ble = self.ble
        if ble is not None:
            try:
                for _ in range(READS_PER_POLL):
                    n = ble.readinto(buf)
                    if not n:
                        break
                    parser.feed(buf, n)
            except Exception as e:  # the link stopped: said in the readout, not retried
                self.ble = None
                self.ble_why = str(e) or type(e).__name__
                ble.close()
        for port in self.ports:
            any_ = getattr(port, "any", None)
            # Ask first where the port can say: reading an empty USB port
            # still costs a transfer.
            if any_ is not None and not any_():
                continue
            # A merged port hands over one message a read, so read until
            # it's empty, but leave a flood for the next tick.
            for _ in range(READS_PER_POLL):
                n = port.readinto(buf)
                if not n:
                    break
                parser.feed(buf, n)

    def close(self):
        self.set_ble(False)
        ports = self.ports
        self.ports = []
        for port in ports:
            try:
                port.close()
            except Exception:
                pass
        if self._usb:
            self._usb = False
            try:
                import usb.core

                usb.core.stop()
            except Exception:
                pass


class Parser:
    """MIDI bytes to calls on *sink*, from every channel.

    *sink* has ``note_on(note, velocity, channel)``, ``note_off(note, channel)``,
    ``control(controller, value, channel)``, ``bend(value, channel)`` (0 to
    16383, centre 8192), ``program(number, channel)`` and ``sysex(message)``,
    with channels counted from 0. *message* is the whole message, F0 to F7,
    in a buffer the parser uses again: copy what you keep. Running status is
    followed; real-time and system common messages are skipped, and so is a
    system exclusive message longer than `SYSEX_MAX`.
    """

    def __init__(self, sink):
        self.sink = sink
        self._status = 0
        self._first = -1
        self._sysex = None
        self._length = 0
        self._buf = bytearray(SYSEX_MAX)

    def feed(self, buf, n):
        sink = self.sink
        for i in range(n):
            b = buf[i]
            if b >= 0xF8:  # real time: may land anywhere, even mid-message
                continue
            if b >= 0x80:
                if b == 0xF7 and self._sysex:
                    length = self._length
                    if length < SYSEX_MAX:
                        self._buf[length] = 0xF7
                        sink.sysex(memoryview(self._buf)[:length + 1])
                self._first = -1
                self._sysex = b == 0xF0
                if self._sysex:
                    self._buf[0] = 0xF0
                    self._length = 1
                # System common carries no running status: drop its data.
                self._status = b if b < 0xF0 else 0
                continue
            if self._sysex:
                # One too long is counted past the end, and dropped at its F7.
                if self._length < SYSEX_MAX:
                    self._buf[self._length] = b
                    self._length += 1
                continue
            status = self._status
            if not status:
                continue
            kind = status & 0xF0
            if kind == 0xC0:
                sink.program(b, status & 0x0F)
                continue
            if kind == 0xD0:
                continue
            if self._first < 0:
                self._first = b
                continue
            first = self._first
            self._first = -1
            if kind == 0x90:
                if b:
                    sink.note_on(first, b, status & 0x0F)
                else:
                    sink.note_off(first, status & 0x0F)
            elif kind == 0x80:
                sink.note_off(first, status & 0x0F)
            elif kind == 0xB0:
                sink.control(first, b, status & 0x0F)
            elif kind == 0xE0:
                sink.bend(first | (b << 7), status & 0x0F)
