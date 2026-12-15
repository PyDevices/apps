# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Synth Station's tests: the MIDI parser here, the whole app in station_check.py.

station_check.py runs on CPython and on unix MicroPython (from
``OMNIPYTHON_MICROPYTHON``, ``micropython`` on PATH, or a ``bin/micropython``
in a folder above this one, with LVGL and audiodsp). Both need
audioinstruments and applibs.ui.controls on the path:
``SYNTHSTATION_PATH`` adds folders in front (``:``-separated), for a
checkout of either. With no MicroPython its half is skipped loudly;
``OMNIPYTHON_REQUIRE_MICROPYTHON=1`` makes that a failure.
"""

from pathlib import Path
import os
import shutil
import subprocess
import types
import sys
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
LIB = TESTS.parents[1]  # the apps folder, which holds the synthstation package
#: An omnipython checkout: its lib/ (audiodev) and packages/midiports. From the anchor, next to this repo.
PYDEVICES = Path(os.environ.get("OMNIPYTHON_DIR", TESTS.parents[2].parent / "omnipython"))
CHECK = TESTS / "station_check.py"
EXTRA = [p for p in os.environ.get("SYNTHSTATION_PATH", "").split(":") if p]
PATH = EXTRA + [str(LIB), str(PYDEVICES / "packages" / "midiports")]
#: Exercise the selected audiodev even when the interpreter freezes an older one.
REPO_LIB = str(PYDEVICES / "lib")

sys.path[:0] = [str(LIB), REPO_LIB]

sys.path.insert(0, str(TESTS))

import _fake_links  # noqa: E402
from synthstation import midi  # noqa: E402
from synthstation.midi import Parser  # noqa: E402


def _micropython():
    explicit = os.environ.get("OMNIPYTHON_MICROPYTHON")
    if explicit:
        return explicit
    found = shutil.which("micropython")
    if found:
        return found
    for parent in TESTS.parents:
        candidate = parent / "bin" / "micropython"
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            return str(candidate)
    return None


class Sink:
    def __init__(self):
        self.got = []

    def note_on(self, note, velocity, channel):
        self.got.append(("on", note, velocity, channel))

    def note_off(self, note, channel):
        self.got.append(("off", note, channel))

    def control(self, controller, value, channel):
        self.got.append(("cc", controller, value, channel))

    def bend(self, value, channel):
        self.got.append(("bend", value, channel))

    def program(self, number, channel):
        self.got.append(("program", number, channel))


def parse(*chunks):
    sink = Sink()
    parser = Parser(sink)
    for chunk in chunks:
        data = bytearray(chunk)
        parser.feed(data, len(data))
    return sink.got


class MidiParser(unittest.TestCase):
    def test_messages_on_any_channel(self):
        got = parse([0x90, 60, 100, 0x83, 60, 0, 0xB9, 74, 12, 0xE2, 0, 64, 0xC5, 7])
        self.assertEqual(
            got, [("on", 60, 100, 0), ("off", 60, 3), ("cc", 74, 12, 9), ("bend", 8192, 2), ("program", 7, 5)])

    def test_running_status_and_velocity_zero(self):
        got = parse([0x90, 60, 100, 62, 90, 60, 0])
        self.assertEqual(got, [("on", 60, 100, 0), ("on", 62, 90, 0), ("off", 60, 0)])

    def test_a_pad_message_carries_its_channel(self):
        self.assertEqual(parse([0x99, 36, 100, 0x89, 36, 0]), [("on", 36, 100, 9), ("off", 36, 9)])

    def test_a_message_split_across_reads(self):
        self.assertEqual(parse([0x90, 60], [100]), [("on", 60, 100, 0)])

    def test_real_time_inside_a_message_and_sysex_are_skipped(self):
        got = parse([0x90, 60, 0xF8, 100, 0xF0, 1, 2, 3, 0xF7, 0xB0, 1, 5])
        self.assertEqual(got, [("on", 60, 100, 0), ("cc", 1, 5, 0)])

    def test_data_after_system_common_is_not_a_note(self):
        self.assertEqual(parse([0x90, 60, 100, 0xF3, 4, 61, 100]), [("on", 60, 100, 0)])


def _run(interpreter, *args):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS)] + PATH + [REPO_LIB, env.get("PYTHONPATH", "")])
    env["MICROPYPATH"] = ":".join([str(TESTS)] + PATH + [REPO_LIB, ".frozen"])
    return subprocess.run(
        [interpreter, "-X", "heapsize=256M", str(CHECK)] + list(args) if "micropython" in interpreter
        else [interpreter, str(CHECK)] + list(args),
        cwd=str(TESTS), env=env, capture_output=True, text=True, timeout=1800)


class WebInputs(unittest.TestCase):
    """The browser's branch of Inputs, with webmidi stood in for."""

    def _open(self, names, why=None):
        port = types.SimpleNamespace(names=names, why=why, any=lambda: 3, closed=[])
        port.readinto = mock.Mock(side_effect=[3, None])
        port.close = lambda: port.closed.append(True)
        webmidi = types.SimpleNamespace(page_in=lambda: port)
        package = types.ModuleType("midiports")
        package.webmidi = webmidi
        with mock.patch.object(midi.sys, "platform", "webassembly"), \
                mock.patch.dict(sys.modules, {"midiports": package, "midiports.webmidi": webmidi}):
            return midi.Inputs().open(), port

    def test_a_browser_opens_web_midi_and_polls_it(self):
        inputs, port = self._open(["Keys"])
        self.assertEqual(inputs.kind, "web")
        self.assertIsNone(inputs.why)
        self.assertEqual(inputs.names(), ["Keys"])
        inputs.poll(mock.Mock())
        self.assertEqual(port.readinto.call_count, 2)  # until it's empty
        inputs.close()
        self.assertEqual(port.closed, [True])

    def test_names_stay_empty_until_the_browser_says_yes(self):
        inputs, _ = self._open([])
        self.assertEqual(inputs.kind, "web")
        self.assertEqual(inputs.names(), [])

    def test_no_midiports_is_said_rather_than_raised(self):
        with mock.patch.object(midi.sys, "platform", "webassembly"), \
                mock.patch.dict(sys.modules, {"midiports": None}):
            inputs = midi.Inputs().open()
        self.assertIsNone(inputs.kind)
        self.assertEqual(inputs.why, "midiports isn't installed")


class BoardLinks(unittest.TestCase):
    """A board's MIDI is the links chosen for ``midi.in`` in Connections,
    stood in for here, and no Bluetooth or USB device of Synth Station's own."""

    def setUp(self):
        self.fake = _fake_links.install()
        self.sink = Sink()
        self.parser = Parser(self.sink)
        patcher = mock.patch.object(midi, "sys", types.SimpleNamespace(platform="esp32"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self, running=None, ours=True):
        """Inputs().open() on a board; *running* None has no usb.core at all."""
        modules = {}
        calls = []
        if running is not None:
            core = types.ModuleType("usb.core")
            core.running = lambda: running
            core.stop = lambda: calls.append("stop")
            usb = types.ModuleType("usb")
            usb.__path__ = []
            usb.core = core
            port = types.SimpleNamespace(devices=[], close=lambda: None)
            host = types.ModuleType("midiports.usb_host")
            host.all_ports = lambda: calls.append("all_ports") or (port, None)
            modules = {"usb": usb, "usb.core": core, "midiports.usb_host": host}
            sys.modules["midiports"].usb_host = host
        for patcher in (mock.patch.dict(sys.modules, modules), mock.patch.object(midi, "_host_ours", lambda: ours)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return midi.Inputs().open(), calls

    def test_nothing_chosen_says_where_to_choose(self):
        inputs, _ = self._open()
        self.assertEqual(inputs.kind, "board")
        self.assertEqual(inputs.why, midi.NO_LINK)
        self.assertEqual(inputs.names(), [])

    def test_the_link_chosen_is_read_and_a_new_choice_moves_it(self):
        port, = self.fake.choose("Paired device over Bluetooth")
        inputs, _ = self._open()
        self.assertEqual(inputs.names(), ["Paired device over Bluetooth"])
        port.send((0x90, 60, 100))
        port.send((0x81, 64, 0))
        inputs.poll(self.parser)
        self.assertEqual(self.sink.got, [("on", 60, 100, 0), ("off", 64, 1)])
        first = self.fake.merged[-1]
        self.fake.choose("MIDI socket")
        inputs.open_chosen()
        self.assertTrue(first.closed)
        self.assertEqual(inputs.names(), ["MIDI socket"])

    def test_a_link_that_stops_is_said(self):
        port, = self.fake.choose("Paired device over Bluetooth")
        inputs, _ = self._open()
        port.fail(OSError("radio gone"))
        inputs.poll(self.parser)
        self.assertIsNone(inputs.chosen)
        self.assertEqual(inputs.why, "MIDI: radio gone")

    def test_no_bluetooth_or_usb_device_of_its_own(self):
        self.assertFalse(hasattr(midi.Inputs, "set_ble"))
        inputs, _ = self._open()
        inputs.close()
        self.assertEqual(self.fake.made, [])

    def test_a_running_host_is_joined_and_left_running(self):
        inputs, calls = self._open(running=True)
        self.assertEqual(inputs.kind, "usb", inputs.why)
        inputs.close()
        self.assertEqual(calls, ["all_ports"])

    def test_a_host_it_started_is_stopped_on_close(self):
        inputs, calls = self._open(running=False)
        inputs.close()
        self.assertEqual(calls, ["all_ports", "stop"])

    def test_the_one_usb_port_of_an_s2_or_s3_is_left_alone(self):
        inputs, calls = self._open(running=False, ours=False)
        self.assertEqual(calls, [], "no host started")
        self.assertEqual(inputs.kind, "board")
        self.assertEqual(inputs.why, midi.NO_LINK)


class AudioOutCounts(unittest.TestCase):
    """Through audio_out on a board, Synth Station's underruns are the I2S
    driver's count, not the swing between the pump's byte totals."""

    def setUp(self):
        self.starved = 0
        self.counts = dict(blocks=1, bytes=0, busy_us=0, slowest_us=0, sink_bytes=0,
                           starved_available=True)
        bp = types.ModuleType("board_peripherals")
        dev = types.ModuleType("audiodev")
        dev.pump = types.SimpleNamespace(health=lambda: self.counts)
        self.mods = mock.patch.dict(sys.modules, {"board_peripherals": bp, "audiodev": dev})
        self.mods.start()
        from synthstation import audio

        self.out = audio.Output(None)
        self.out._out = types.SimpleNamespace(pumped=True)

    def tearDown(self):
        self.mods.stop()

    def step(self, swing):
        h = self.counts
        h["blocks"] += 1
        h["bytes"] += 1024
        h["busy_us"] += 1000
        h["sink_bytes"] += 1024
        h["dma_bytes"] = h["sink_bytes"] + swing
        h["starved"] = self.starved
        return self.out.load()

    def test_swing_is_not_an_underrun(self):
        for swing in (0, 176, 700, 1024, 1400, 300, 1700):
            self.step(swing)
        self.assertEqual(self.out.underruns, 0)
        self.assertEqual(self.out.starved_ms(), 0)

    def test_driver_count_is(self):
        self.step(500)
        self.starved = 1920  # 10 ms at 48 kHz stereo
        self.step(500)
        self.step(500)
        self.starved = 0  # the channel reopened and counts again from 0
        self.step(500)
        self.starved = 960
        self.step(500)
        self.assertEqual(self.out.underruns, 2)
        self.assertEqual(self.out.starved_ms(), 15)


class CanPlay(unittest.TestCase):
    """Synth Station opens on a board only where there's somewhere to play."""

    def output(self, bp):
        with mock.patch.dict(sys.modules, {"board_peripherals": bp}):
            from synthstation import audio

            return audio.Output(None)

    def test_a_config_with_no_audio_out_cannot_play(self):
        self.assertFalse(self.output(types.ModuleType("board_peripherals")).can_play)

    def test_a_config_with_audio_out_can_play(self):
        bp = types.ModuleType("board_peripherals")
        bp.audio_out = lambda fmt, **kwargs: None
        self.assertTrue(self.output(bp).can_play)


class AudioChoice(unittest.TestCase):
    def setUp(self):
        from synthstation import audio
        from synthstation.station import Station

        self.pump = mock.Mock()
        self.pump.available.side_effect = lambda feature: feature == "FixedI2SDriver"
        self.board = mock.Mock()
        self.scope = mock.Mock()
        self.scope.follow.return_value = []
        self.kit = types.SimpleNamespace(CONNECTED="connected", selection=mock.Mock(return_value=[]))
        self.inst = types.SimpleNamespace(output=object())
        volume = types.SimpleNamespace(track=lambda out: out)
        self.enterContext(mock.patch.dict(sys.modules, {
            "board_peripherals": self.board,
            "audiodev": types.SimpleNamespace(pump=self.pump, AudioFormat=lambda *args: args),
            "applibs.app": types.SimpleNamespace(volume=volume),
        }))
        self.enterContext(mock.patch.object(audio, "endpointkit", self.kit))

        station = self.station = Station.__new__(Station)
        station._retry_output = False
        station._mix = None
        station.output = self.out = audio.Output(self.scope, on_move=station._output_moved)
        self.addCleanup(self.out.close)
        self.move = self.scope.follow.call_args.args[1]

    def choose(self, name, state="connected"):
        ep = types.SimpleNamespace(id=name, label=name, provider=mock.Mock(), state=state, error=None)
        self.kit.selection.return_value = [name]
        self.move([ep])
        return ep.provider.open_out

    def test_first_panel_is_ready_before_playback_starts(self):
        player = self.choose("usb-audio-out:headset").return_value
        station = self.station
        station.catalog = ()
        station.channel = 0
        station.prefs = {}
        part = mock.Mock()
        part.adapter.instrument = self.inst
        station.parts = {0: part}
        station.loading = True
        station._restored = False
        station._add = mock.Mock()
        station._fill_menus = mock.Mock()
        station._status_tick = mock.Mock()
        station._open_panel = mock.Mock(side_effect=player.play.assert_not_called)
        station._load("tonewheel3")
        station._open_panel.assert_called_once()
        player.play.assert_called_once_with(self.inst.output)

    def test_move_from_codec_to_usb_to_bluetooth_and_back(self):
        self.choose("board-out:main")
        self.out.start(self.inst)
        self.pump.FixedI2SDriver.assert_called_once()
        usb = self.choose("usb-audio-out:headset")
        self.pump.owner().stop.assert_called_once_with(self.out)
        self.board.audio_power.assert_called_with(False)
        usb.return_value.play.assert_called_once_with(self.inst.output)
        bt = self.choose("bt-out:speaker")
        usb.return_value.close.assert_called_once()
        bt.return_value.play.assert_called_once_with(self.inst.output)
        self.choose("board-out:main")
        bt.return_value.close.assert_called_once()
        self.assertEqual(self.pump.FixedI2SDriver.call_count, 2)

    def test_disconnect_stops_playback_until_the_speaker_returns(self):
        from synthstation.station import lv

        usb = self.choose("usb-audio-out:headset")
        station = self.station
        part = mock.Mock()
        part.adapter.instrument = self.inst
        station.parts = {0: part}
        station.prefs = {}
        station.panel = mock.Mock()
        station._meters = mock.Mock()
        station._timers = []
        station.splash = mock.Mock()
        station.notice = mock.Mock()
        station._place_menu = mock.Mock()
        station._open_panel = mock.Mock()
        self.assertTrue(station._play())
        self.move([])
        station.splash.remove_flag.assert_called_with(lv.obj.FLAG.HIDDEN)
        station.notice.set_text.assert_called_with(
            "No sound out: Cannot play through Audio Out: usb-audio-out:headset is unavailable")
        self.assertFalse(station._playing)
        self.assertIsNone(station._meters)
        self.assertIsNone(station.panel)
        self.assertIsNone(self.out.instrument)
        usb.return_value.close.assert_called_once()
        self.pump.FixedI2SDriver.assert_not_called()
        order = mock.Mock()
        station._fill_menus = order.fill_menus
        station._open_panel = order.open_panel
        again = self.choose("usb-audio-out:headset")
        again.return_value.play.assert_called_once_with(self.inst.output)
        self.assertEqual(station._playing, (part,))
        self.assertEqual(order.mock_calls, [mock.call.fill_menus(), mock.call.open_panel()])

    def test_disconnected_and_failed_players_never_open_the_codec(self):
        self.choose("bt-out:speaker", "available")
        with self.assertRaisesRegex(RuntimeError, "speaker.*not connected"):
            self.out.start(self.inst)
        usb = self.choose("usb-audio-out:headset")
        usb.return_value.play.side_effect = OSError("busy")
        with self.assertRaisesRegex(RuntimeError, "headset.*busy"):
            self.out.start(self.inst)
        usb.return_value.detach.assert_called_once()
        usb.return_value.close.assert_called_once()
        self.pump.FixedI2SDriver.assert_not_called()
        self.board.audio_out.assert_not_called()


class _Station:
    interpreter = None

    def setUp(self):
        if self.interpreter is None:
            message = "no micropython binary: the Synth Station checks did NOT run on MicroPython"
            if os.environ.get("OMNIPYTHON_REQUIRE_MICROPYTHON") == "1":
                self.fail(message)
            sys.stderr.write("\n*** " + message + " ***\n")
            self.skipTest(message)

    def test_every_instrument_opens_plays_and_follows_the_keyboard(self):
        result = _run(self.interpreter)
        out = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("RESULT OK", out)


class CPythonStation(_Station, unittest.TestCase):
    interpreter = sys.executable


class MicroPythonStation(_Station, unittest.TestCase):
    interpreter = _micropython()


if __name__ == "__main__":
    unittest.main()
