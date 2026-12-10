# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.media.synth: "Board synth" under MIDI out, loaded on the first note and
let go when it's quiet.

    python -m unittest discover -s tests/appkit -p test_synth.py

It needs endpointkit, midiports (with ``add_backend``) and multimer from the
omnipython checkout (``OMNIPYTHON_LIB``, or one beside this repository), and
skips without them. The engine, the audio output, the places and the App's
timers are stand-ins, so what's checked is when the synth loads, plays,
leaves and lets go, not the sound.
"""

import contextlib
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from _harness import OMNIPYTHON_LIB

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib")
_PACKAGES = None if OMNIPYTHON_LIB is None else OMNIPYTHON_LIB.parent / "packages"


def _has_add_backend():
    if _PACKAGES is None:
        return False
    try:
        with open(_PACKAGES / "midiports" / "midiports" / "endpoints.py") as f:
            return "def add_backend" in f.read()
    except OSError:
        return False


class _Timer:
    def __init__(self, ms, fn):
        self.ms, self.fn, self.live = ms, fn, True

    @property
    def running(self):
        return self.live

    def deinit(self):
        self.live = False

    cancel = deinit


class _App:
    def __init__(self):
        self.timers = []

    def every(self, ms, fn):
        t = _Timer(ms, fn)
        self.timers.append(t)
        return t

    def live(self, ms):
        return [t for t in self.timers if t.live and t.ms == ms]


class _Pool:
    def __init__(self):
        self.now = 0

    def sounding(self):
        return self.now


class _Module:
    made = []

    def __init__(self, rate, channels, bank=None, cache_bytes=None):
        self.bank, self.cache_bytes = bank, cache_bytes
        self.loaded = None
        self.error = None
        self.fed = []
        self.fills = 0
        self.closed = False
        self.master_level = 0.7
        self.on_master = None
        self.voice_pool = _Pool()
        self.output = object()
        _Module.made.append(self)

    def prepare(self):
        self.loaded = object()

    def feed(self, data):
        self.fed.append(bytes(data))

    def fill(self):
        self.fills += 1

    def keep_up(self):
        pass

    def set_master(self, level):
        self.master_level = level

    def panic(self):
        pass

    def close(self):
        self.closed = True


class _Out:
    opened = []

    def __init__(self, fmt, **kw):
        self.kw = kw
        self.app = None
        self.playing = None
        self.closed = False
        _Out.opened.append(self)

    def attach(self, app):
        self.app = app

    def detach(self):
        self.app = None

    def play(self, source):
        self.playing = source

    def stop(self):
        self.playing = None

    def close(self):
        self.closed = True

    def set_volume(self, level):
        pass


class _Places:
    def __init__(self, found=("/sd/soundfonts/gm.sf2",)):
        self.found = list(found)
        self.holders = {}

    def hold(self, owner, write=False, on_remount=None):
        self.holders[id(owner)] = on_remount
        return (True, None)

    def release(self, owner):
        self.holders.pop(id(owner), None)

    def files(self, name, suffixes):
        return list(self.found)

    def where_text(self, name):
        return "the card's soundfonts folder"


class _Case(unittest.TestCase):
    def setUp(self):
        for path in (str(_PACKAGES / "endpointkit"), str(_PACKAGES / "midiports"), str(OMNIPYTHON_LIB)):
            sys.path.insert(0, path)
            self.addCleanup(sys.path.remove, path)
        import endpointkit
        from midiports import endpoints

        self.ek = endpointkit
        self.endpoints = endpoints
        self.registry = endpointkit.Registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.places = _Places()
        data = types.SimpleNamespace(
            desktop=lambda: False,
            root=lambda: self.tmp.name,
            join=os.path.join,
            makedirs=lambda p: None,
        )
        package = types.ModuleType("applibs.app")
        package.__path__ = [os.path.join(_LIB, "applibs", "app")]
        package.data, package.places = data, self.places
        _Module.made, _Out.opened = [], []
        engine = types.ModuleType("soundmodule.engine")
        engine.Module = _Module
        engine.board_cache_bytes = lambda: 2097152
        engine.deferred = lambda module: contextlib.nullcontext()
        soundmodule = types.ModuleType("soundmodule")
        soundmodule.engine = engine
        audiodev = types.ModuleType("audiodev")
        audiodev.AudioFormat = lambda rate, channels, bits: (rate, channels, bits)
        bp = types.ModuleType("board_peripherals")
        bp.audio_out = _Out
        bp.powered = []
        bp.audio_power = lambda on, volume=None: bp.powered.append((on, volume))
        self.bp = bp
        patch = mock.patch.dict(sys.modules, {
            "applibs.app": package, "soundmodule": soundmodule, "soundmodule.engine": engine,
            "audiodev": audiodev, "board_peripherals": bp,
        })
        patch.start()
        self.addCleanup(patch.stop)
        # The stand-in package's path is lib/applibs/app, so applibs.app.services and
        # applibs.media.synth are this checkout's, sharing its data and places.
        synth = importlib.import_module("applibs.media.synth")
        services = importlib.import_module("applibs.app.services")
        self.clock = [1000]
        synth.ticks_ms = lambda: self.clock[0]
        synth.ticks_diff = lambda a, b: a - b
        synth.REGISTRY = self.registry
        self.synth, self.services = synth, services
        self.app = _App()
        self.addCleanup(services._reset)

    def start(self):
        self.assertEqual(self.services.boot(self.app, names=("synth",)), ["synth"])
        service = self.services.get("synth")
        self.assertIsNotNone(service)
        return service

    def play_note(self, note=b"\x90\x3c\x64"):
        self.registry.select("midi.out", "synth:board")
        self.endpoints.fan_out().write(note)


@unittest.skipIf(not _has_add_backend(), "needs midiports with add_backend from an omnipython checkout")
class SynthTest(_Case):
    def test_listed_under_midi_out(self):
        self.start()
        ids = [ep.id for ep in self.registry.endpoints("midi.out")]
        self.assertIn("synth:board", ids)
        self.assertEqual(self.registry.find("synth:board").label, "Board synth")

    def test_a_browser_page_lists_no_second_board_synth(self):
        # A page lists the computer's own synth as its "Board synth"; this
        # one still plays for midiEngine there, unlisted.
        self.synth.BROWSERS = (sys.platform,)
        service = self.start()
        self.assertNotIn("synth:board", [ep.id for ep in self.registry.endpoints("midi.out")])
        service.write(b"\x90\x3c\x64")
        self.assertEqual(service.module.fed, [b"\x90\x3c\x64"])

    def test_nothing_loads_until_the_first_note(self):
        service = self.start()
        self.assertEqual(_Module.made, [])
        self.assertEqual(self.places.holders, {})
        self.play_note()
        self.assertIsNotNone(service.module)
        self.assertEqual(service.module.bank, "/sd/soundfonts/gm.sf2")
        self.assertEqual(service.module.fed, [b"\x90\x3c\x64"])
        self.assertIn(id(service), self.places.holders)

    def test_first_note_joins_the_pump(self):
        service = self.start()
        self.play_note()
        self.assertTrue(service.playing)
        out = _Out.opened[0]
        self.assertIs(out.app, self.app)
        self.assertIs(out.playing, service.module.output)
        self.assertEqual(self.bp.powered, [(True, self.synth.CODEC_VOLUME)])
        fill = self.app.live(self.synth.FILL_MS)
        self.assertEqual(len(fill), 1)
        fill[0].fn(fill[0])
        self.assertEqual(service.module.fills, 1)

    def test_quiet_leaves_the_pump_then_lets_the_bank_go(self):
        service = self.start()
        self.play_note()
        module = service.module
        look = self.app.live(self.synth.WATCH_MS)[0]
        self.clock[0] += self.synth.QUIET_MS
        module.voice_pool.now = 1  # a long note still sounding keeps it playing
        look.fn(look)
        self.assertTrue(service.playing)
        module.voice_pool.now = 0
        look.fn(look)
        self.assertFalse(service.playing)
        self.assertTrue(_Out.opened[0].closed)
        self.assertEqual(self.app.live(self.synth.FILL_MS), [])
        self.assertIs(service.module, module)  # the bank stays open a while
        self.clock[0] += self.synth.DROP_MS
        look.fn(look)
        self.assertIsNone(service.module)
        self.assertTrue(module.closed)
        self.assertEqual(self.places.holders, {})
        self.assertFalse(look.live)

    def test_next_note_after_a_drop_loads_again(self):
        service = self.start()
        self.play_note()
        service.drop()
        self.play_note(b"\x90\x40\x64")
        self.assertEqual(service.loads, 2)
        self.assertTrue(service.playing)
        self.assertEqual(service.module.fed, [b"\x90\x40\x64"])

    def test_shed_gives_the_bank_back_when_nothing_sounds(self):
        service = self.start()
        self.assertFalse(self.services.shed())
        self.play_note()
        service.module.voice_pool.now = 2
        self.assertFalse(self.services.shed())
        self.assertIsNotNone(service.module)
        service.module.voice_pool.now = 0
        self.assertTrue(self.services.shed())
        self.assertIsNone(service.module)

    def test_budget_is_the_boards_unless_settings_say(self):
        self.start()
        self.play_note()
        self.assertEqual(_Module.made[0].cache_bytes, 2097152)
        self.synth.save({"budget": 1048576})
        self.assertTrue(_Module.made[0].closed)
        self.play_note()
        self.assertEqual(_Module.made[1].cache_bytes, 1048576)

    def test_chosen_soundfont_then_first_found_when_its_gone(self):
        service = self.start()
        chosen = os.path.join(self.tmp.name, "piano.sf2")
        with open(chosen, "wb") as f:
            f.write(b"RIFF")
        self.synth.save({"soundfont": chosen})
        self.play_note()
        self.assertEqual(service.bank, chosen)
        os.remove(chosen)
        service.drop()
        self.play_note()
        self.assertEqual(service.bank, "/sd/soundfonts/gm.sf2")

    def test_no_soundfont_says_why_and_holds_nothing(self):
        self.places.found = []
        service = self.start()
        self.play_note()
        self.assertIsNone(service.module)
        self.assertIn("No SoundFont", service.error)
        self.assertEqual(self.places.holders, {})
        self.assertEqual(_Out.opened, [])

    def test_a_writable_remount_drops_the_bank(self):
        service = self.start()
        self.play_note()
        module = service.module
        self.places.holders[id(service)]()
        self.assertIsNone(service.module)
        self.assertTrue(module.closed)

    def test_off_takes_it_off_the_list_and_on_lists_it_again(self):
        self.start()
        self.play_note()
        module = _Module.made[0]
        self.synth.save({"on": False})
        self.assertIsNone(self.registry.find("synth:board"))
        self.assertTrue(module.closed)
        self.assertFalse(self.synth.settings()["on"])
        self.assertIsNone(self.synth.get())
        self.synth.save({"on": True})
        self.assertIsNotNone(self.registry.find("synth:board"))
        self.assertIs(self.synth.get(), self.services.get("synth"))

    def test_on_until_turned_off_and_off_is_kept(self):
        self.assertTrue(self.synth.settings()["on"])
        self.start()
        self.synth.save({"on": False, "midi_in": False})
        with open(os.path.join(self.tmp.name, self.services.FILE)) as f:
            self.assertEqual(json.load(f), {"synth": {"on": False, "midi_in": False}})
        self.services._reset()
        self.assertNotIn("synth", self.services.boot(self.app))  # the alarms are on by default too
        self.assertIsNone(self.registry.find("synth:board"))

    def test_settings_a_board_already_kept_still_read(self):
        # Before it was a service the synth kept every key, its defaults too.
        kept = {"synth": {"on": True, "soundfont": None, "budget": 1048576, "midi_in": True}}
        with open(os.path.join(self.tmp.name, ".services.json"), "w") as f:
            json.dump(kept, f)
        self.start()
        self.play_note()
        self.assertEqual(_Module.made[0].cache_bytes, 1048576)

    def test_a_low_heap_restart_sheds_it(self):
        service = self.start()
        self.play_note()
        launcher = importlib.import_module("applibs.app.launcher")
        self.assertTrue(launcher._shed_services())
        self.assertIsNone(service.module)


@unittest.skipIf(not _has_add_backend(), "needs midiports with add_backend from an omnipython checkout")
class MidiInTest(_Case):
    """"MIDI in plays the synth": read every MIDI_MS, aside while midi.in is pinned."""

    def setUp(self):
        super().setUp()

        class Keys(self.ek.Provider):
            kind = "midi.in"
            name = "keys"
            state = self.ek.AVAILABLE
            told = state

            def scan(self):
                return [self.endpoint("k1", "Keyboard", self.state)]

            def poll(self):
                # As midiports' providers do: news only when the state moved.
                if self.state == self.told:
                    return None
                self.told = self.state
                return self.scan()

        self.keys = Keys()
        self.registry.register(self.keys)

    def reading(self):
        return self.app.live(self.synth.MIDI_MS)

    def reads_per_ask(self):
        return -(-self.synth.LINK_MS // self.synth.MIDI_MS)

    def test_reads_only_while_an_input_is_chosen(self):
        self.start()
        self.assertEqual(self.reading(), [])
        self.registry.select("midi.in", "keys:k1")
        self.assertEqual(len(self.reading()), 1)
        self.registry.select("midi.in", None)
        self.assertEqual(self.reading(), [])

    def test_a_pin_on_midi_in_steps_it_aside(self):
        self.start()
        self.registry.select("midi.in", "keys:k1")
        self.registry.pin("midi.in", "keys:k1", "synthstation")
        self.assertEqual(self.reading(), [])
        self.registry.unpin("synthstation")
        self.assertEqual(len(self.reading()), 1)

    def test_step_aside_and_back(self):
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        service.step_aside("midiengine")
        self.assertEqual(self.reading(), [])
        service.step_back("midiengine")
        self.assertEqual(len(self.reading()), 1)

    def test_off_stops_listening(self):
        self.start()
        self.services.stop("synth")
        self.registry.select("midi.in", "keys:k1")
        self.assertEqual(self.reading(), [])

    def test_setting_off_stops_reading(self):
        self.start()
        self.registry.select("midi.in", "keys:k1")
        self.synth.save({"midi_in": False})
        self.assertEqual(self.reading(), [])

    def test_the_bank_opens_when_the_chosen_controller_connects(self):
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        self.assertIsNone(service.module)  # still looking for it
        self.keys.state = self.ek.CONNECTED
        self.registry.refresh("midi.in")
        self.assertIsNotNone(service.module)  # ready before the first note
        self.assertTrue(service.playing)  # and so is the output

    def test_a_connected_controller_chosen_opens_the_bank(self):
        self.keys.state = self.ek.CONNECTED
        self.registry.refresh("midi.in")
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        self.assertIsNotNone(service.module)

    def test_the_bank_opens_as_the_controller_connects_with_no_one_else_polling(self):
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        self.keys.state = self.ek.CONNECTED  # no status bar polls endpointkit here
        timer = self.reading()[0]
        for _ in range(self.reads_per_ask()):
            timer.fn(timer)
        self.assertIsNotNone(service.module)
        self.assertTrue(service.playing)

    def test_only_the_chosen_inputs_provider_is_asked(self):
        class Other(self.ek.Provider):
            kind = "midi.in"
            name = "other"
            polls = 0

            def scan(self):
                return [self.endpoint("o1", "Other")]

            def poll(self):
                self.polls += 1

        other = self.registry.register(Other())
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        timer = self.reading()[0]
        for _ in range(3 * self.reads_per_ask()):
            timer.fn(timer)
        self.assertEqual(other.polls, 0)
        self.assertIsNone(service.module)

    def test_a_reached_controller_with_no_bank_isnt_polled_for(self):
        service = self.start()
        polls = []
        keys_poll = self.keys.poll
        self.keys.poll = lambda: polls.append(1) or keys_poll()
        self.registry.select("midi.in", "keys:k1")
        timer = self.reading()[0]
        for _ in range(3 * self.reads_per_ask()):
            timer.fn(timer)
        self.assertEqual(len(polls), 3)  # one every LINK_MS while it's looked for
        self.keys.state = self.ek.CONNECTED
        self.registry.refresh("midi.in")
        service.drop()  # reached, and the bank let go after a long quiet
        del polls[:]
        for _ in range(3 * self.reads_per_ask()):
            timer.fn(timer)
        self.assertEqual(polls, [])

    def test_no_input_chosen_leaves_the_bank_closed(self):
        self.keys.state = self.ek.CONNECTED
        service = self.start()
        self.registry.refresh("midi.in")
        self.assertIsNone(service.module)

    def test_what_it_reads_plays(self):
        service = self.start()
        self.registry.select("midi.in", "keys:k1")
        service._inputs = types.SimpleNamespace(read=lambda: b"\x90\x45\x50", close=lambda: None, chosen=lambda: None)
        timer = self.reading()[0]
        timer.fn(timer)
        self.assertEqual(service.module.fed, [b"\x90\x45\x50"])
        self.assertTrue(service.playing)


class _Link:
    """A controller's link: what it has waiting, and the error that stopped it."""

    def __init__(self, error=None):
        self.error = error
        self.waiting = b""
        self.connected = False
        self.closed = False
        self.asked = 0


class _LinkIn:
    """A port on a `_Link`, as midiports' BLE ports read: once the link has
    stopped and nothing is left, ``any()`` raises what stopped it, every time."""

    def __init__(self, link):
        self.link = link

    def any(self):
        self.link.asked += 1
        if self.link.error is not None and not self.link.waiting:
            raise self.link.error
        return len(self.link.waiting)

    def read(self, nbytes=None):
        got, self.link.waiting = self.link.waiting, b""
        return got or None

    def close(self):
        self.link.closed = True


class _Pads:
    """A midiports backend with two controllers, each opened as a new `_Link`."""

    DIRECTIONS = ("in",)
    NAMES = {"in": "pads"}
    LOCAL_IDS = True

    def __init__(self, midiports):
        self.midiports = midiports
        self.links = {"p1": [], "p2": []}
        #: What a link opened from now on has already stopped with, or None.
        self.opens_stopped = None

    def available(self):
        return [self.midiports.PortInfo(name, name, self.midiports.IN) for name in self.links]

    def open_port(self, info):
        link = _Link(self.opens_stopped)
        self.links[info.id].append(link)
        return _LinkIn(link)

    def linked(self, info):
        links = self.links[info.id]
        return bool(links) and links[-1].connected and links[-1].error is None


@unittest.skipIf(not _has_add_backend(), "needs midiports with add_backend from an omnipython checkout")
class StoppedLinkTest(_Case):
    """A chosen input whose link stopped: said once, left alone, opened again."""

    ERROR = AttributeError("'NoneType' object has no attribute 'data'")

    def setUp(self):
        super().setUp()
        import midiports

        self.pads = _Pads(midiports)
        self.endpoints.add_backend(self.pads, self.registry)
        self.addCleanup(self.endpoints.remove_backend, self.pads, self.registry)
        self.lines = []
        patch = mock.patch("builtins.print", lambda *a, **k: self.lines.append(" ".join(str(x) for x in a)))
        patch.start()
        self.addCleanup(patch.stop)

    def said(self):
        return [line for line in self.lines if "MIDI in" in line]

    def choose(self, *ids):
        self.registry.select("midi.in", ["pads:%s" % i for i in ids])
        return self.app.live(self.synth.MIDI_MS)[0]

    def run_for(self, timer, ms):
        for _ in range(ms // self.synth.MIDI_MS):
            self.clock[0] += self.synth.MIDI_MS
            timer.fn(timer)

    def test_a_stopped_link_is_said_once_over_many_reads(self):
        self.start()
        timer = self.choose("p1")
        self.pads.opens_stopped = self.ERROR  # opened again, it stops again
        self.pads.links["p1"][-1].error = self.ERROR
        self.run_for(timer, 10000)  # 2500 reads: about 4 a second on a board's timer
        self.assertEqual(len(self.said()), 1, self.said()[:3])
        self.assertIn("'NoneType' object has no attribute 'data'", self.said()[0])
        # Left alone between tries: each link opened is asked once or twice, not every read.
        links = self.pads.links["p1"]
        self.assertGreater(len(links), 1)
        self.assertLessEqual(sum(link.asked for link in links), 2 * len(links))

    def test_it_plays_again_when_the_controller_comes_back(self):
        service = self.start()
        timer = self.choose("p1")
        dead = self.pads.links["p1"][-1]
        dead.error = self.ERROR
        self.run_for(timer, 100)
        self.assertEqual(len(self.said()), 1)
        self.run_for(timer, self.synth.RETRY_MS)  # opened again, as choosing it again would
        self.assertTrue(dead.closed)
        link = self.pads.links["p1"][-1]
        self.assertIsNot(link, dead)
        link.connected = True  # the controller is back
        link.waiting = b"\x90\x3c\x64"
        self.run_for(timer, self.synth.MIDI_MS)
        self.assertIsNotNone(service.module)
        self.assertEqual(service.module.fed, [b"\x90\x3c\x64"])
        # A stop after it worked is said again: once.
        link.error = self.ERROR
        self.run_for(timer, 1000)
        self.assertEqual(len(self.said()), 2)

    def test_the_other_inputs_play_while_one_is_stopped(self):
        service = self.start()
        timer = self.choose("p1", "p2")
        self.pads.links["p1"][-1].error = self.ERROR
        self.run_for(timer, 100)
        self.pads.links["p2"][-1].waiting = b"\x90\x40\x64"
        self.run_for(timer, self.synth.MIDI_MS)
        self.assertIsNotNone(service.module)
        self.assertEqual(service.module.fed, [b"\x90\x40\x64"])

    def test_choosing_it_again_says_its_next_stop(self):
        self.start()
        timer = self.choose("p1")
        self.pads.links["p1"][-1].error = self.ERROR
        self.run_for(timer, 100)
        self.registry.select("midi.in", None)
        timer = self.choose("p1")
        self.pads.links["p1"][-1].error = self.ERROR
        self.run_for(timer, 100)
        self.assertEqual(len(self.said()), 2)

    def test_a_provider_that_fails_its_poll_is_said_once(self):
        self.start()

        class Broken(self.ek.Provider):
            kind = "midi.in"
            name = "broken"

            def scan(self):
                return [self.endpoint("b1", "Broken")]

            def poll(self):
                raise OSError("radio gone")

        self.registry.register(Broken())
        self.registry.select("midi.in", "broken:b1")
        timer = self.app.live(self.synth.MIDI_MS)[0]
        self.run_for(timer, 5000)
        self.assertEqual(len(self.said()), 1, self.said()[:3])


if __name__ == "__main__":
    unittest.main()
