# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The MIDI Controller app: the bytes each control sends, mapping edits, the
saved settings, what comes back, the ways out, and every view on the screen
at 800 x 480 and at 480 x 320 with no text cut off or drawn over.

    python -m unittest tests.test_midicontroller

The screen checks run `midicontroller_contract.py` in a fresh interpreter,
against omnipython's ``midiports`` from ``$OMNIPYTHON_DIR`` (or a ``omnipython``
checkout beside this one) and LVGL for CPython. Without them they skip,
unless ``MIDICONTROLLER_REQUIRE=1`` says they must run.
"""

import errno
import importlib.util
import json
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)


def _load(name):
    # The app's logic modules on their own: the package's __init__ needs LVGL.
    path = os.path.join(ROOT, "apps", "midicontroller", name + ".py")
    spec = importlib.util.spec_from_file_location("midicontroller_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


surface = _load("surface")
links = _load("links")
Surface = surface.Surface


class Out:
    def __init__(self):
        self.sent = []

    def write(self, buf, nbytes):
        self.sent.append(bytes(buf[:nbytes]))
        return nbytes


def _since(a, b):
    return a - b


class SendTest(unittest.TestCase):
    def setUp(self):
        self.out = Out()
        self.s = Surface(out=self.out)

    def test_each_kind_of_control_sends_its_message(self):
        s = self.s
        s.press("pad0", 1.0)
        s.release("pad0")
        s.move("knob4", 100)
        s.move("fader15", 5)
        s.move("x", 127)
        s.press("tr3")
        s.release("tr3")
        s.move("mod", 64)
        self.assertEqual(self.out.sent, [
            bytes([0x90, 36, 127]), bytes([0x80, 36, 0]),
            bytes([0xB0, 74, 100]), bytes([0xB0, 117, 5]), bytes([0xB0, 16, 127]),
            bytes([0xB0, 23, 127]), bytes([0xB0, 23, 0]), bytes([0xB0, 1, 64]),
        ])

    def test_the_channel_setting_moves_everything(self):
        self.s.set("channel", 10)
        self.s.press("pad3")
        self.s.move("knob0", 1)
        self.assertEqual([m[0] for m in self.out.sent], [0x99, 0xB9])

    def test_mixer_strips_play_on_their_own_channels(self):
        self.s.set("channel", 3)
        self.s.move("mix0", 90)
        self.s.move("mix7", 91)
        self.s.press("mute1")
        self.s.press("solo7")
        self.assertEqual(self.out.sent, [bytes([0xB2, 7, 90]), bytes([0xB9, 7, 91]), bytes([0xB3, 14, 127]),
                                         bytes([0xB9, 15, 127])])

    def test_the_strips_wrap_past_channel_16(self):
        self.s.set("channel", 16)
        self.s.move("mix1", 1)
        self.assertEqual(self.out.sent, [bytes([0xB0, 7, 1])])

    def test_a_toggle_flips_and_its_release_sends_nothing(self):
        s = self.s
        s.press("mute2")
        self.assertIsNone(s.release("mute2"))
        s.press("mute2")
        self.assertEqual(self.out.sent, [bytes([0xB2, 14, 127]), bytes([0xB2, 14, 0])])

    def test_velocity_comes_from_the_touch_unless_fixed(self):
        s = self.s
        s.press("pad0", 0.0)
        s.press("pad0", 1.0)
        s.set("velocity", 100)
        s.press("pad0", 0.0)
        self.assertEqual([m[2] for m in self.out.sent], [32, 127, 100])

    def test_banks_move_the_pads_sixteen_notes_at_a_time(self):
        s = self.s
        s.set("bank", 2)
        s.press("pad0")
        self.assertEqual(self.out.sent[-1][1], 68)
        self.assertEqual(s.describe("pad15"), "B5")
        s.remap("pad15", number=120)
        self.assertEqual(s.describe("pad15"), "-")
        self.assertIsNone(s.press("pad15"), "a pad pushed past 127 plays nothing")

    def test_the_keys_follow_the_octave(self):
        s = self.s
        s.key(0, True, 1.0)
        s.set("octave", 2)
        s.key(13, True, 1.0)
        s.key(13, False)
        self.assertEqual(self.out.sent, [bytes([0x90, 60, 127]), bytes([0x90, 49, 127]), bytes([0x80, 49, 0])])

    def test_all_notes_off_on_every_channel_in_use(self):
        self.s.panic()
        self.assertEqual(self.out.sent, [bytes([0xB0 | ch, 123, 0]) for ch in range(8)])

    def test_a_port_that_fails_says_so_and_keeps_going(self):
        class Gone:
            def write(self, buf, n):
                raise OSError("unplugged")

        s = Surface(out=Gone())
        s.press("pad0")
        self.assertEqual(s.error, "unplugged")
        self.assertEqual(s.sent, 0)
        self.assertEqual(s.last, bytes([0x90, 36, 103]))


class MappingTest(unittest.TestCase):
    def test_a_pad_can_become_a_cc_and_a_knob_cannot_become_a_note(self):
        s = Surface(out=Out())
        s.remap("pad0", kind=surface.CC, number=64)
        s.remap("knob0", kind=surface.NOTE, number=200)
        self.assertEqual(s.map["pad0"], ("cc", 64))
        self.assertEqual(s.map["knob0"], ("cc", 127))
        s.press("pad0")
        s.release("pad0")
        self.assertEqual(s.out.sent, [bytes([0xB0, 64, 103]), bytes([0xB0, 64, 0])])

    def test_reset_puts_one_or_all_back(self):
        s = Surface()
        s.remap("pad0", number=1)
        s.remap("pad1", number=2)
        s.reset("pad0")
        self.assertEqual(s.map["pad0"], ("note", 36))
        self.assertEqual(s.map["pad1"], ("note", 2))
        s.reset()
        self.assertEqual(s.map, surface.DEFAULT_MAP)

    def test_the_saved_file_holds_only_what_differs_and_reads_back(self):
        s = Surface()
        self.assertEqual(s.config(), {})
        s.set("channel", 5)
        s.set("output", "pc:Loop")
        s.remap("fader3", number=11)
        saved = json.loads(json.dumps(s.config()))
        self.assertEqual(saved, {"channel": 5, "output": "pc:Loop", "map": {"fader3": ["cc", 11]}})
        again = Surface(saved)
        self.assertEqual(again.settings, s.settings)
        self.assertEqual(again.map, s.map)

    def test_a_bad_file_keeps_the_defaults(self):
        s = Surface({"channel": 99, "velocity": -4, "map": {"pad0": ["sysex", 1], "nope": ["cc", 1],
                                                              "knob1": ["cc", 300], "knob2": "x"}})
        self.assertEqual(s.settings["channel"], 16)
        self.assertEqual(s.settings["velocity"], 0)
        self.assertEqual(s.map, surface.DEFAULT_MAP)


class FeedTest(unittest.TestCase):
    def test_what_comes_in_moves_the_controls_it_matches(self):
        s = Surface()
        moved = s.feed(bytes([0xB0, 74, 99, 0x90, 37, 80, 0x80, 37, 0, 0xB3, 7, 5, 0xB0, 9, 9]))
        self.assertEqual(moved, [("knob4", 99), ("pad1", 80), ("pad1", 0), ("mix3", 5)])
        self.assertEqual(s.values["knob4"], 99)

    def test_a_control_just_moved_by_hand_ignores_its_echo(self):
        s = Surface()
        s.move("knob0", 50, now=1000)
        self.assertEqual(s.feed(bytes([0xB0, 70, 10]), 1000 + surface.HOLD_MS - 1, _since), [])
        self.assertEqual(s.values["knob0"], 50)
        self.assertEqual(s.feed(bytes([0xB0, 70, 10]), 1000 + surface.HOLD_MS, _since), [("knob0", 10)])

    def test_a_remap_is_heard_at_once(self):
        s = Surface()
        s.feed(b"")
        s.remap("knob0", number=20)
        self.assertEqual(s.feed(bytes([0xB0, 20, 1])), [("knob0", 1), ("tr0", 1)])

    def test_running_bytes_and_short_messages_are_stepped_over(self):
        s = Surface()
        self.assertEqual(s.feed(bytes([5, 0xF8, 0xC0, 3, 0xD0, 9, 0xB0, 70, 4, 0xB0, 71])), [("knob0", 4)])


OMNIPYTHON = os.getenv("OMNIPYTHON_DIR") or os.path.join(ROOT, "..", "omnipython")
_KIT = os.path.join(OMNIPYTHON, "packages", "endpointkit")
_MIDIPORTS = os.path.join(OMNIPYTHON, "packages", "midiports")
# endpointkit imports boarddev, which is in omnipython's lib/.
_LIB = os.path.join(OMNIPYTHON, "lib")
HAVE_KIT = os.path.isdir(_KIT) and os.path.isdir(_MIDIPORTS)
NO_KIT = "endpointkit and midiports aren't at %s: set OMNIPYTHON_DIR" % OMNIPYTHON


def _has_page_ports():
    """Whether that midiports lists a browser page's ports in endpointkit
    (an omnipython pinned from before it doesn't)."""
    path = os.path.join(_MIDIPORTS, "midiports", "webmidi.py")
    if not os.path.isfile(path):
        return False
    with open(path) as f:
        return "def request(" in f.read()


HAVE_PAGE_PORTS = HAVE_KIT and (_has_page_ports() or os.getenv("MIDICONTROLLER_REQUIRE") == "1")
NO_PAGE_PORTS = "the midiports at %s is from before a page's ports were in endpointkit" % OMNIPYTHON
HAVE_BOARD_LINKS = HAVE_KIT and (os.path.isfile(os.path.join(_MIDIPORTS, "midiports", "onboard.py"))
                                  or os.getenv("MIDICONTROLLER_REQUIRE") == "1")
NO_BOARD_LINKS = "the midiports at %s is from before a board's links were in endpointkit" % OMNIPYTHON


class _Port:
    def __init__(self, info):
        self.info = info
        self.sent = bytearray()
        self.inbox = bytearray()
        self.closed = False

    def write(self, buf, nbytes):
        self.sent += bytes(buf[:nbytes])
        return nbytes

    def readinto(self, buf, nbytes=None):
        n = min(len(buf), len(self.inbox))
        if not n:
            return None
        buf[:n] = self.inbox[:n]
        del self.inbox[:n]
        return n

    def close(self):
        self.closed = True


class _Desk:
    """A computer's MIDI ports, as midiports.endpoints' backend sees them."""

    __name__ = "midiports.linux"

    def __init__(self, outs=("Synth", "Loop"), ins=("Loop",)):
        self.outs = list(outs)
        self.ins = list(ins)
        self.ports = {}

    def available(self):
        from midiports import PortInfo

        return [PortInfo(id="%s:%s" % (way, name), name=name, direction=way)
                for way, names in (("out", self.outs), ("in", self.ins)) for name in names]

    def open_port(self, info):
        port = self.ports[(info.name, info.direction)] = _Port(info)
        return port


class _Page(_Desk):
    """A browser page's Web MIDI, as midiports.webmidi is its backend."""

    __name__ = "midiports.webmidi"

    def __init__(self, state="idle", why_not=None):
        _Desk.__init__(self, outs=(), ins=())
        self._state = state
        self._why = why_not
        self.asked = 0
        self._changes = 0

    def state(self):
        return self._state

    def why(self):
        return self._why

    def request(self):
        self.asked += 1
        self._state = "asking"
        self._changes += 1

    def changes(self):
        return self._changes

    def grant(self, outs):
        self._state = "granted"
        self.outs = list(outs)
        self._changes += 1

    def available(self):
        return _Desk.available(self) if self._state == "granted" else []


class _Connections:
    """endpointkit's registry with this test's MIDI ports registered, and the
    platform the links see."""

    platform = "linux"

    def setUp(self):
        sys.path[:0] = [_KIT, _MIDIPORTS, _LIB]
        self.saved = {k: sys.modules.get(k) for k in ("machine", "_usbhost", "bledev")}
        sys.modules.update({"machine": None, "_usbhost": None, "bledev": None})
        import endpointkit
        from midiports import endpoints

        self.kit, self.endpoints = endpointkit, endpoints
        # The registry may keep a provider even if its first scan raises.
        self.addCleanup(self._reset_connections)
        self.backend = self.make_backend()
        endpoints._providers.clear()
        endpoints.register(backend=self.backend)
        links.sys = types.SimpleNamespace(platform=self.platform)

    def make_backend(self):
        return _Desk()

    def _reset_connections(self):
        links.sys = sys
        for kind in ("midi.in", "midi.out"):
            self.kit.select(kind, None)
        for provider in self.kit.registry.providers():
            self.kit.unregister(provider)
        self.endpoints._providers.clear()
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        del sys.path[:3]



@unittest.skipUnless(HAVE_KIT, NO_KIT)
class ComputerLinksTest(_Connections, unittest.TestCase):
    """On a computer: the outputs the Connections picker lists."""

    def test_a_computer_offers_the_outputs_connections_lists(self):
        self.assertEqual(links.choices(), [("out:linux-midi-out:Synth", "Synth"), ("out:linux-midi-out:Loop", "Loop")])

    def test_an_output_chosen_here_is_the_devices_choice(self):
        link = links.open_link("out:linux-midi-out:Loop")
        self.assertEqual(self.kit.selection("midi.out"), ["linux-midi-out:Loop"])
        link.write(b"\x90\x3c\x64")
        self.assertEqual(bytes(self.backend.ports[("Loop", "out")].sent), b"\x90\x3c\x64")
        self.assertEqual(link.status(), "MIDI out: Loop")
        # Chosen in the picker instead: the controller plays there now.
        self.kit.select("midi.out", "linux-midi-out:Synth")
        link.write(b"\x80\x3c\x00")
        self.assertEqual(bytes(self.backend.ports[("Synth", "out")].sent), b"\x80\x3c\x00")
        self.assertEqual(link.status(), "MIDI out: Synth")
        link.close()
        self.assertFalse(self.backend.ports[("Synth", "out")].closed, "the picker's port stays open")

    def test_what_comes_back_is_the_inputs_chosen_in_connections(self):
        link = links.open_link("out:linux-midi-out:Loop")
        self.assertEqual(link.read_into(bytearray(8)), 0)
        self.kit.select("midi.in", "linux-midi-in:Loop")
        self.backend.ports[("Loop", "in")].inbox += b"\xb0\x46\x10"
        buf = bytearray(8)
        self.assertEqual(link.read_into(buf), 3)
        self.assertEqual(bytes(buf[:3]), b"\xb0\x46\x10")

    def test_an_output_not_here_yet_waits_for_it(self):
        link = links.open_link("out:linux-midi-out:Gone")
        self.assertEqual(link.status(), "MIDI out: waiting for Gone")
        self.backend.outs.append("Gone")
        self.kit.refresh("midi.out")
        link.write(b"\xfa")
        self.assertEqual(bytes(self.backend.ports[("Gone", "out")].sent), b"\xfa")
        with self.assertRaises(ValueError):
            links.open_link("serial")

    def test_a_computer_opens_on_its_own_outputs(self):
        keys = [k for k, _ in links.choices()]
        self.assertEqual(keys, ["out:linux-midi-out:Synth", "out:linux-midi-out:Loop"])
        self.assertEqual(links.default(keys), "out:linux-midi-out:Synth")
        self.assertIsNone(links.default(["ble"]), "with no MIDI out of its own it opens nothing")
        self.assertIn("Connections", links.missing())

    def test_a_computer_offers_no_usb_host_even_where_micropython_carries_it(self):
        # Desktop MicroPython's _usbhost has host_start, which starts nothing.
        usbhost = types.SimpleNamespace(host_start=lambda classes=(): set())
        midiports = sys.modules["midiports"]
        for platform in ("linux", "darwin", "win32"):
            links.sys = types.SimpleNamespace(platform=platform)
            with self.subTest(platform=platform), \
                    mock.patch.dict(sys.modules, {"_usbhost": usbhost, "midiports.usb_host": types.ModuleType("usb_host")}), \
                    mock.patch.object(midiports, "usb_host", sys.modules["midiports.usb_host"], create=True):
                self.assertNotIn("host", [k for k, _ in links.choices()])

    def test_a_board_opens_on_its_first_way_out(self):
        links.sys = types.SimpleNamespace(platform="esp32")
        self.assertEqual(links.default(["host", "ble"]), "host")



@unittest.skipUnless(HAVE_PAGE_PORTS, NO_PAGE_PORTS)
class BrowserLinksTest(_Connections, unittest.TestCase):
    """In a browser page, nothing is listed until the person allows MIDI."""

    platform = "webassembly"

    def make_backend(self):
        return _Page()

    def test_allowing_midi_asks_the_browser_then_plays_the_first_output(self):
        self.assertEqual(links.choices(), [("out:webmidi-midi-out:allow", "Allow MIDI")])
        self.assertEqual(self.backend.asked, 0, "nothing asks before the app opens a way out")
        link = links.open_link("out:webmidi-midi-out:allow")
        self.assertEqual(self.backend.asked, 1)
        self.assertEqual(link.status(), "MIDI out: allow MIDI when the browser asks")
        self.backend.grant(["General MIDI Synth", "Loopback"])
        self.kit.poll()
        link.poll()
        self.assertEqual(self.kit.selection("midi.out"), ["webmidi-midi-out:General MIDI Synth"])
        self.assertEqual(link.status(), "MIDI out: General MIDI Synth")
        link.write(b"\x90\x3c\x64")
        self.assertEqual(bytes(self.backend.ports[("General MIDI Synth", "out")].sent), b"\x90\x3c\x64")
        self.assertEqual(links.choices(), [("out:webmidi-midi-out:General MIDI Synth", "General MIDI Synth"),
                                           ("out:webmidi-midi-out:Loopback", "Loopback")])

    def test_a_page_offers_no_usb_even_where_the_build_carries_it(self):
        usbhost = types.SimpleNamespace(host_start=lambda: None)
        with mock.patch.dict(sys.modules, {"_usbhost": usbhost}):
            self.assertEqual([k for k, _ in links.choices()], ["out:webmidi-midi-out:allow"])

    def test_a_browser_without_web_midi_says_so(self):
        self.backend._state, self.backend._why = "unsupported", "This browser has no Web MIDI"
        self.kit.refresh("midi.out")
        self.assertEqual(links.choices(), [])
        self.assertIn("This browser has no Web MIDI", links.missing())
        with self.assertRaises(OSError):
            links.open_link("out:webmidi-midi-out:allow")


class BoardLinksTest(unittest.TestCase):
    """A board's own ways out: Bluetooth LE as a peripheral, USB as a device."""

    def setUp(self):
        self.saved = {k: sys.modules.get(k) for k in ("machine", "_usbhost", "bledev", "midiports", "endpointkit")}
        midiports = types.ModuleType("midiports")
        midiports.__path__ = []
        # No endpointkit: the picker's links aren't what these tests look at.
        sys.modules.update({"machine": None, "_usbhost": None, "bledev": None, "midiports": midiports,
                            "endpointkit": None})
        links.sys = types.SimpleNamespace(platform="esp32")

    def tearDown(self):
        links.sys = sys
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_a_board_with_a_usb_host_port_offers_it(self):
        usbhost = types.SimpleNamespace(host_start=lambda classes=(): set())
        midiports = sys.modules["midiports"]
        with mock.patch.dict(sys.modules, {"_usbhost": usbhost, "midiports.usb_host": types.ModuleType("usb_host")}), \
                mock.patch.object(midiports, "usb_host", sys.modules["midiports.usb_host"], create=True):
            self.assertEqual(links.choices(), [("host", "USB host")])

    def test_fixed_speed_fallback_also_reports_a_busy_port(self):
        core = types.SimpleNamespace()
        usb = types.SimpleNamespace(core=core)
        starts = mock.Mock(side_effect=(OSError(errno.EOPNOTSUPP, "fixed speed"), False))
        connections = types.SimpleNamespace(start_usb_host=starts, usb_host_status=lambda: "A USB host is using this port.")
        modules = {"usb": usb, "usb.core": core,
                   "applibs.app": types.SimpleNamespace(connections=connections)}
        with mock.patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(OSError, "USB host is using this port"):
                links._start_host()
        self.assertEqual(starts.call_args_list, [mock.call(full_speed=True), mock.call()])

    def test_a_board_with_nothing_offers_nothing(self):
        links.sys = types.SimpleNamespace(platform="rp2")
        self.assertEqual(links.choices(), [])
        self.assertIn("midiports", links.missing())

    def test_a_board_offers_no_ble_of_its_own_beside_the_pickers(self):
        # A board's Bluetooth is "Paired device over Bluetooth" in Connections.
        bledev = types.ModuleType("bledev")
        bledev.__path__ = []
        bledev.auto = types.SimpleNamespace(backend_name=lambda: "mpble")
        bledev.midi = types.ModuleType("bledev.midi")
        with mock.patch.dict(sys.modules, {"bledev": bledev, "bledev.auto": bledev.auto, "bledev.midi": bledev.midi}):
            self.assertNotIn("ble", [k for k, _ in links.choices()])

    def test_a_computer_offers_ble_where_it_can_be_a_peripheral(self):
        for backend, offered in (("webble", False), ("bleak", False), ("winrt", True)):
            bledev = types.ModuleType("bledev")
            bledev.__path__ = []
            bledev.auto = types.SimpleNamespace(backend_name=lambda backend=backend: backend)
            bledev.midi = types.ModuleType("bledev.midi")
            links.sys = types.SimpleNamespace(platform="win32")
            with self.subTest(backend=backend), mock.patch.dict(
                    sys.modules, {"bledev": bledev, "bledev.auto": bledev.auto, "bledev.midi": bledev.midi}):
                self.assertEqual(("ble", "Bluetooth LE") in links.choices(), offered)


class _Link:
    """One end of a board's two-way MIDI link: what it was sent, and what's waiting."""

    def __init__(self):
        self.sent = bytearray()
        self.inbox = bytearray()
        self.closed = False

    def write(self, buf, nbytes=None):
        n = len(buf) if nbytes is None else nbytes
        self.sent += bytes(buf[:n])
        return n

    def any(self):
        return len(self.inbox)

    def readinto(self, buf, nbytes=None):
        return _Port.readinto(self, buf, nbytes)

    def take_timestamp(self):
        return None

    def close(self):
        self.closed = True


@unittest.skipUnless(HAVE_BOARD_LINKS, NO_BOARD_LINKS)
class BoardChosenLinksTest(_Connections, unittest.TestCase):
    """On a board: its own links, as the Connections picker lists them."""

    platform = "esp32"

    def make_backend(self):
        from midiports import onboard

        self.wire = _Link()
        self.opened = []

        def opener():
            self.opened.append(True)
            return self.wire, self.wire

        return onboard.Link("ble-device", onboard.BLE_LABEL, opener, lambda link: link[0].close(), onboard.DEVICE)

    def test_a_board_offers_its_links_from_the_picker(self):
        self.assertEqual(links.choices(), [("out:ble-device-midi-out:0", "Paired device over Bluetooth")])
        self.assertEqual(links.default([k for k, _ in links.choices()]), "out:ble-device-midi-out:0")
        self.assertEqual(self.opened, [], "listing a link opens nothing")

    def test_a_note_goes_out_and_comes_back_through_the_chosen_link(self):
        link = links.open_link("out:ble-device-midi-out:0")
        self.assertEqual(self.kit.selection("midi.out"), ["ble-device-midi-out:0"])
        link.write(b"\x90\x3c\x64")
        self.assertEqual(bytes(self.wire.sent), b"\x90\x3c\x64")
        self.assertEqual(link.status(), "MIDI out: Paired device over Bluetooth")
        self.kit.select("midi.in", "ble-device-midi-in:0")
        self.assertEqual(len(self.opened), 1, "both ways share the one link")
        self.wire.inbox += b"\xb0\x46\x10"
        buf = bytearray(8)
        self.assertEqual(link.read_into(buf), 3)
        self.assertEqual(bytes(buf[:3]), b"\xb0\x46\x10")
        link.close()
        self.assertFalse(self.wire.closed, "the picker's link stays open for the next program")

    def test_an_old_usb_choice_is_no_longer_a_way_out(self):
        with self.assertRaises(ValueError):
            links.open_link("usb")


class BleLinkTest(unittest.TestCase):
    def test_it_advertises_connects_and_advertises_again(self):
        import asyncio

        class Conn:
            up = True

            def is_connected(self):
                return Conn.up

        class Port:
            connection = Conn()
            sent = []

            def write(self, buf, n):
                Port.sent.append(bytes(buf[:n]))

            def readinto(self, buf, n=None):
                return None

            async def close(self):
                pass

        serves = []

        async def serve(ble, name):
            # Advertises until a central connects.
            serves.append(name)
            while not Conn.up:
                await asyncio.sleep(0)
            return Port()

        class Loop:
            """asyncio's sleep_ms and run on CPython, where sleep takes seconds."""

            def __init__(self):
                self.loop = asyncio.new_event_loop()

            def create_task(self, coro):
                return self.loop.create_task(coro)

            async def sleep_ms(self, ms):
                await asyncio.sleep(0)

            def run(self, coro):
                return self.loop.run_until_complete(coro)

        loop = Loop()
        links_yield = links._yield

        async def _yield():
            await asyncio.sleep(0)

        links._yield = _yield
        real_bledev = sys.modules.get("bledev")
        # bledev.step is what runs a pass on a board; here the pretend loop does.
        sys.modules["bledev"] = types.SimpleNamespace(step=lambda: loop.run(_yield()))
        try:
            link = links.BleLink(types.SimpleNamespace(serve=serve), object(), loop)
            self.assertIn("advertising", link.status())
            link.poll()
            link.poll()
            self.assertEqual(link.status(), "BLE: connected")
            link.write(bytes([0x90, 36, 100]))
            self.assertEqual(Port.sent, [bytes([0x90, 36, 100])])
            Conn.up = False
            for _ in range(4):
                link.poll()
            self.assertIn("disconnected", link.status())
            with self.assertRaises(OSError):
                link.write(bytes([0x90, 36, 100]))
            Conn.up = True
            for _ in range(4):
                link.poll()
            self.assertEqual(len(serves), 2, "it advertised again")
            link.close()
            self.assertTrue(link._task.done())
        finally:
            links._yield = links_yield
            if real_bledev is None:
                del sys.modules["bledev"]
            else:
                sys.modules["bledev"] = real_bledev
            loop.loop.close()

    def test_it_runs_on_cpythons_asyncio_with_no_loop_running(self):
        import asyncio

        class Conn:
            def is_connected(self):
                return True

        class Port:
            connection = Conn()

            async def close(self):
                pass

        async def serve(ble, name):
            await asyncio.sleep(0)
            return Port()

        link = links.BleLink(types.SimpleNamespace(serve=serve), object(), asyncio)
        self.assertIn("advertising", link.status())
        for _ in range(3):
            link.poll()
        self.assertEqual(link.status(), "BLE: connected")
        link.close()
        self.assertTrue(link._task.done())


def _omnipython():
    return os.getenv("OMNIPYTHON_DIR") or os.path.join(ROOT, "..", "omnipython")


class ScreenTest(unittest.TestCase):
    def test_every_view_on_the_screen(self):
        required = os.getenv("MIDICONTROLLER_REQUIRE") == "1"
        try:
            import lvgl  # noqa: F401
        except ImportError:
            if required:
                raise
            self.skipTest("LVGL for CPython isn't installed")
        # The bench's 800 x 480 panels, and the smallest screen the app is for.
        for screen in ("800x480", "480x320"):
            with self.subTest(screen=screen):
                env = dict(os.environ, OMNIPYTHON_DIR=_omnipython(), MIDICONTROLLER_SCREEN=screen)
                r = subprocess.run(
                    [sys.executable, os.path.join(TESTS, "midicontroller_contract.py")],
                    capture_output=True, text=True, timeout=180, env=env,
                )
                if r.returncode == 2 and not required:
                    self.skipTest(r.stdout.strip())
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
