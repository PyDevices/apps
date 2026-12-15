# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""MIDI in: every keyboard the program can reach, read as one stream.

`Inputs` is adapted from Synth Station's ``midi.py`` (PyDevices/apps, MIT;
see NOTICE). On Windows and Linux it's every MIDI input port the computer
has, and in a browser every input the browser offers.

On a board it's every MIDI device plugged into the USB host port, beside the
board's own links chosen for ``midi.in`` in Connections: a connected USB host,
a paired device over Bluetooth, a MIDI socket (`Inputs.open_chosen`). Those
links are the board's, opened once for every app, so FM Synth opens no USB
device or Bluetooth link of its own. On an ESP32-S2 or S3 the host port is
the board's one USB port, the computer's and the REPL's, so the hub is heard
only while something the person chose runs the USB host.

`Parser` turns the bytes into calls on an object you pass: notes, controllers,
pitch bend and program changes, and each whole system exclusive message, so a
32-voice bank or a single voice sent from an editor arrives in one piece.
"""

import sys

#: What ``Inputs.why`` says when a computer has no MIDI input at all.
NO_INPUT = "no MIDI input on this computer"
#: What it says on a board with no hub to hear and no link chosen.
NO_LINK = "no MIDI in: choose one in Connections"
#: The platforms that are a computer, with MIDI ports of their own.
DESKTOPS = ("win32", "linux", "darwin")
#: The platforms that are a browser page, whose MIDI inputs are Web MIDI's:
#: MicroPython's WebAssembly port and Pyodide.
BROWSERS = ("webassembly", "emscripten")
#: The most reads of one port in one poll.
READS_PER_POLL = 64
#: The longest system exclusive message kept: a 32-voice bank.
SYSEX_MAX = 4104


def open_chosen():
    """``(port, names)`` of the board's links chosen for ``midi.in`` (the
    Connections picker, or ``endpointkit.select``), read as one port through
    ``midiports.endpoints``, which opened them; None when none is chosen, or
    endpointkit isn't installed, or the board has no link to register."""
    try:
        import endpointkit
        from midiports import endpoints
    except ImportError:
        return None
    try:
        endpoints.register()  # the Shell's picker registers them too: whichever is first
    except OSError:
        return None
    port = endpoints.merged_in()
    mine = getattr(port, "providers", (port.provider,))
    chosen = [ep for ep in endpointkit.selected("midi.in") if ep.provider in mine]
    if not chosen:
        port.close()
        return None
    return port, " + ".join(ep.label for ep in chosen)


def _host_ours():
    """Whether FM Synth may start the board's USB host, or join it running,
    as the Shell decides (`applibs.app.connections.usb_host_ours`)."""
    from applibs.app import connections

    return connections.usb_host_ours()


def _name(dev):
    """A USB device's product string, or its vid:pid when it has none."""
    try:
        product = dev.product
    except Exception:  # a device that won't answer a string request
        product = None
    return product or "%04x:%04x" % (dev.idVendor, dev.idProduct)


class Inputs:
    """The open MIDI inputs, read together.

    ``kind`` is ``"usb"`` (a board's hub), ``"board"`` (a board with no
    hub to hear), ``"desktop"``, ``"web"`` or None when there's nothing to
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
        #: On a board, the links chosen in Connections read as one port, and their names.
        self.chosen = None
        self.chosen_names = None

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
        self.kind = "board"
        self.open_chosen()
        try:
            import usb.core

            running = usb.core.running  # PyUSB on a desktop has no host to start
        except (ImportError, AttributeError):
            running = None
        if running is not None and not _host_ours():
            # An ESP32-S2's or S3's one USB port is the computer's and the REPL's.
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
            self.why = None
            return self
        if self.chosen is None:
            self.why = NO_LINK
        return self

    def open_chosen(self):
        """Read the board's links chosen for ``midi.in`` now, in place of the
        ones read before: call it when the choice changes."""
        port = self.chosen
        self.chosen = self.chosen_names = None
        if port is not None:
            port.close()  # the picker's links stay open for the next program
        found = open_chosen()
        if found is not None:
            self.chosen, self.chosen_names = found
            if self.why == NO_LINK:
                self.why = None
        elif self.kind == "board":
            self.why = NO_LINK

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

    # ---- reading --------------------------------------------------------------

    def names(self):
        """The devices heard now, as a list of strings."""
        if self.kind == "usb":
            found = [_name(d) for d in getattr(self.ports[0], "devices", ())]
        elif self.kind == "web":
            found = list(self.ports[0].names)
        elif self.kind == "board":
            found = []
        else:
            found = list(self._desktop_names)
        if self.chosen_names:
            found.append(self.chosen_names)
        return found

    def poll(self, parser):
        """Feed everything waiting on every port to *parser*."""
        buf = self._buf
        chosen = self.chosen
        if chosen is not None:
            try:
                data = chosen.read() if chosen.any() else None
            except Exception as e:  # the link stopped: said; choosing it again reopens it
                self.chosen = self.chosen_names = None
                self.why = "MIDI: %s" % (e,)
                data = None
            if data:
                parser.feed(data, len(data))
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
        chosen = self.chosen
        self.chosen = self.chosen_names = None
        if chosen is not None:
            chosen.close()  # the picker's links stay open for the next program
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
