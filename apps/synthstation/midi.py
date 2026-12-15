# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""MIDI in: every keyboard the program can reach, read as one stream.

On a board with a USB host port that's every MIDI device plugged into it,
merged by ``midiports.usb_host.all_ports()``; devices plugged in later are
heard too. On Windows
and Linux it's every MIDI input port the computer has, through
``midiports.windows`` or ``midiports.linux``, until inputs are chosen for
``midi.in`` (the connections picker, or `endpointkit.select`): then it's
those, read through ``midiports.endpoints``, which opened them. A browser
page is the same: the inputs chosen for ``midi.in`` once there are any (the
picker lists Web MIDI's), and until then every MIDI input the browser offers,
through ``midiports.webmidi``.

On a board it's also the links chosen for ``midi.in`` in Connections (a
connected USB host, a paired device over Bluetooth, a MIDI socket), read as one
port through ``midiports.endpoints`` (`Inputs.open_chosen`). Those links are
the board's, opened once for every app, so Synth Station opens no Bluetooth or
USB device link of its own. On an ESP32-S2 or S3 the host port is the board's
one USB port, the computer's and the REPL's, so a hub is heard only while
something the person chose runs the USB host.

`Parser` turns the bytes into calls on an object you pass, with no
allocation per message, so a quiet keyboard costs nothing beside the audio.
"""

import sys

#: What ``Inputs.why`` says when a computer has no MIDI input at all.
NO_INPUT = "no MIDI input on this computer"
#: The platforms that are a computer, with MIDI ports of their own.
DESKTOPS = ("win32", "linux", "darwin")
#: The platforms that are a browser page, whose MIDI ports are Web MIDI's.
BROWSERS = ("webassembly", "emscripten")
#: The most reads of one port in one poll.
READS_PER_POLL = 64
#: What ``Inputs.why`` says on a board with no hub to hear and no link chosen.
NO_LINK = "no MIDI in: choose one in Connections"


#: The owner of the pin Synth Station holds on ``midi.in`` while it's open.
OWNER = "synthstation"


class Pin:
    """Synth Station's pin on ``midi.in`` while it's open, which tells the
    device's synth (`applibs.media.synth`) to leave the inputs to it.

    The pin follows the device's choice: an input chosen in Connections
    while Synth Station is open is pinned in its place, so the app moves to
    it as before. A newer pin of another app's is left alone. Without
    endpointkit there's nothing to pin.
    """

    def __init__(self, registry=None):
        self.registry = registry
        self._cb = None
        if registry is None:
            try:
                import endpointkit
            except ImportError:
                return
            self.registry = endpointkit.registry
        self._cb = self.registry.subscribe("midi.in", self._keep)
        self._keep()

    def _keep(self, event=None, kind=None):
        registry = self.registry
        chosen = registry.chosen("midi.in")
        pin = registry.pinned("midi.in")
        if pin is not None and (pin[0] != OWNER or pin[1] == chosen):
            return
        try:
            registry.pin("midi.in", chosen, OWNER, confirm=True)
        except Exception as e:  # noqa: BLE001 - unpinned, the synth reads too: said, not fatal
            print("Synth Station: can't pin MIDI in: %s" % (e,))

    def close(self):
        """Lift the pin: the synth reads MIDI in again."""
        if self._cb is None:
            return
        self.registry.unsubscribe(self._cb)
        self._cb = None
        self.registry.unpin(OWNER, "midi.in")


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
    """Whether Synth Station may start the board's USB host, or join it
    running, as the Shell decides (`applibs.app.connections.usb_host_ours`)."""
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

    ``kind`` is ``"usb"`` (a board's hub), ``"board"`` (a board with no hub
    to hear), ``"desktop"`` (a computer's ports,
    or the ones chosen for ``midi.in`` anywhere), ``"web"`` (every input a
    browser offers, and the page's other tabs) or None when there's nothing to open; ``why`` then says
    why in a sentence. ``names()`` lists the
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

    def _open_chosen(self):
        """Read the computer's inputs chosen for ``midi.in`` as one port;
        False when none is chosen, or endpointkit isn't installed."""
        try:
            import endpointkit
            from midiports import endpoints
        except ImportError:
            return False
        try:
            port = endpoints.merged_in()
        except KeyError:  # the computer's MIDI ports aren't registered
            return False
        # A browser's port reads the page's Web MIDI ports and the other tabs.
        mine = getattr(port, "providers", (port.provider,))
        chosen = [ep for ep in endpointkit.selected("midi.in") if ep.provider in mine]
        if not chosen:
            return False
        self.ports = [port]
        self._desktop_names = [ep.label for ep in chosen]
        self.kind = "desktop"
        return True

    def _open_desktop(self):
        if self._open_chosen():
            return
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
        if self._open_chosen():
            return
        try:
            from midiports import webmidi
        except ImportError:
            self.why = "midiports isn't installed"
            return
        self.ports = [webmidi.page_in()]
        try:
            from midiports import tabs
        except ImportError:  # a midiports from before the tabs
            tabs = None
        if tabs is not None:
            self.ports.append(tabs.page_in())
        self.kind = "web"

    # ---- reading --------------------------------------------------------------

    def names(self):
        """The devices heard now, as a list of strings."""
        if self.kind == "usb":
            found = [_name(d) for d in getattr(self.ports[0], "devices", ())]
        elif self.kind == "web":
            found = [name for port in self.ports for name in port.names]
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
    16383, centre 8192) and ``program(number, channel)``, with channels
    counted from 0. Running status is followed; SysEx, real-time and system
    common messages are skipped.
    """

    def __init__(self, sink):
        self.sink = sink
        self._status = 0
        self._first = -1
        self._sysex = False

    def feed(self, buf, n):
        sink = self.sink
        for i in range(n):
            b = buf[i]
            if b >= 0xF8:  # real time: may land anywhere, even mid-message
                continue
            if b >= 0x80:
                self._first = -1
                self._sysex = b == 0xF0
                # System common carries no running status: drop its data.
                self._status = b if b < 0xF0 else 0
                continue
            status = self._status
            if self._sysex or not status:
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
