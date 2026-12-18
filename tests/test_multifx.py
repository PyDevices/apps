# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""MultiFX's level meter, clip light and pedal chain (``multifx_check.py``)
on CPython and unix MicroPython, then once per planted fault. CircuitPython
checks playback without a pump.

    python -m unittest tests.test_multifx

The interpreters and the audioeffects checkout are found as ``test_engine.py``
finds them, and both interpreters need audiodsp. applibs.app needs multimer, from
OmniPython's ``lib`` (``$OMNIPYTHON_DIR``, or a checkout beside this one) where
the interpreter doesn't have it already. A missing MicroPython is skipped,
loudly.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = str(TESTS.parent)
CHECK = str(TESTS / "multifx_check.py")
OMNI_LIB = os.path.join(os.getenv("OMNIPYTHON_DIR") or os.path.join(ROOT, "..", "omnipython"), "lib")
OMNI = [OMNI_LIB] if os.path.isdir(OMNI_LIB) else []
sys.path.insert(0, str(TESTS))

from test_engine import _find, audio_libs  # noqa: E402

PLANTS = ("noclip", "nomaster", "sparse", "mono", "stays", "keeps_old",
          "nobypass", "forgets", "fifth", "leaks", "nosave", "nolatch", "doubles", "nolearn",
          "nodefault", "nomic", "lags")
#: Plants the saved-boards section catches, which an interpreter without LVGL
#: for applibs.app skips.
NEEDS_LVGL = ("nosave",)
SKIPPED_BOARDS = "SKIP saved and starter boards"


class MultiFXMeterTest(unittest.TestCase):
    def _run(self, kind, plant=None):
        env = dict(os.environ)
        if kind == "cpython":
            env["PYTHONPATH"] = os.pathsep.join([ROOT] + audio_libs() + OMNI + [env.get("PYTHONPATH", "")])
            cmd = [sys.executable, CHECK]
        else:
            exe = _find("OMNIPYTHON_" + kind.upper(), kind)
            if exe is None:
                message = f"no {kind}: MultiFX's meter check did NOT run on it"
                sys.stderr.write("\n*** %s ***\n" % message)
                self.skipTest(message)
            env["MICROPYPATH"] = ":".join([ROOT] + audio_libs() + OMNI + [".frozen"])
            cmd = [exe, "-X", "heapsize=64M", CHECK]
        if plant:
            cmd += ["--plant", plant]
        with self.subTest(plant=plant):
            r = subprocess.run(cmd, env=env, cwd=self.tmp, capture_output=True, text=True, timeout=300)
            out = r.stdout + r.stderr
            if plant is None:
                self.assertEqual(r.returncode, 0, out)
                self.assertIn("all passed", r.stdout, out)
            elif plant in NEEDS_LVGL and SKIPPED_BOARDS in r.stdout:
                sys.stderr.write("\n*** %s: %s, so plant %s did NOT run ***\n" % (kind, SKIPPED_BOARDS, plant))
            else:
                self.assertNotEqual(r.returncode, 0, out)
                self.assertIn("(plant: %s)" % plant, r.stdout, out)

    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_meter_cpython(self):
        self._run("cpython")

    def test_meter_micropython(self):
        self._run("micropython")

    def test_circuitpython_playback(self):
        self._run("circuitpython")

    def test_plants_cpython(self):
        for plant in PLANTS:
            self._run("cpython", plant)

    def test_plants_micropython(self):
        for plant in PLANTS:
            self._run("micropython", plant)


class MultiFXUsbTest(unittest.TestCase):
    def test_live_matches_the_chain_used_for_timing(self):
        from types import SimpleNamespace
        from unittest import mock

        with mock.patch.object(sys, "path", [ROOT] + OMNI + sys.path):
            from apps.multifx import inputs

        # Platform, USB id, native channels, requested channels, chain width.
        for p4, ids, native, request, width in (
            (True, (1, 2), 1, None, 1),
            (True, (1, 2), 2, None, 2),
            (True, (0x1620, 0x0B21), 2, 1, 1),
            (False, (1, 2), 1, None, 2),
            (False, (0x1620, 0x0B21), 2, None, 2),
        ):
            dev = SimpleNamespace(idVendor=ids[0], idProduct=ids[1])
            audio = mock.Mock()
            mic = audio.Microphone.return_value
            mic.channels, mic.converts = request or native, False
            with self.subTest(p4=p4, ids=ids, native=native), \
                    mock.patch.dict(sys.modules, {"usbdev.host.audio": audio}), \
                    mock.patch.object(inputs, "_p4", return_value=p4), \
                    mock.patch.object(inputs, "_usb_mic", return_value=(dev, "USB mic")), \
                    mock.patch.object(inputs, "pump") as pump:
                self.assertEqual(inputs.usb_channels(), width)
                mic.start.assert_not_called()
                live = inputs.open_live()
                audio.Microphone.assert_called_with(dev, rate=48000, bits=16, channels=request)
                self.assertEqual(live.channel_count, width)
                self.assertEqual(live.target, 1024 if width == 1 else 512)
                self.assertEqual(pump.Ring.call_args.kwargs["channel_count"], mic.channels)
                mic.start.assert_called_once_with(live.ring)
                live.close()
                mic.stop.assert_called_once()
                mic.start.side_effect = OSError("interface refused")
                with self.assertRaisesRegex(OSError, "interface refused"):
                    inputs.open_live()


class MultiFXNoSpeakerTest(unittest.TestCase):
    """A board with no speaker gets a screen saying so, not a trip back Home."""

    def test_no_speaker_is_said(self):
        try:
            import lvgl  # noqa: F401
        except ImportError as e:
            if os.environ.get("MULTIFX_REQUIRE"):
                self.fail("no LVGL: %s" % e)
            self.skipTest("no LVGL for CPython: the no-speaker check did NOT run")
        for p in (ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)  # lib/ first: tests/appkit would hide the real one
        from types import SimpleNamespace
        from unittest import mock

        from apps.multifx import app

        # A routed audio_out with nowhere to play raises OSError; a board
        # without any audio transport, ImportError from audiodev.auto.
        for exc in (OSError("this board has no speaker of its own: choose one under Audio out"),
                    ImportError("no usable audio transport")):
            said = []

            def no_speaker(scope, exc=exc):
                raise exc

            with mock.patch.object(app, "App", no_speaker), \
                    mock.patch.object(app.look, "missing", lambda scope, short, text: said.append(short)):
                app.start(SimpleNamespace(on_close=lambda fn: None))  # raised before
            self.assertEqual(said, ["missing: speaker"], type(exc).__name__)
            self.assertIsNone(app.current)


class MultiFXFormatsTest(unittest.TestCase):
    """The recorder's WAV module reads what it writes, and what other tools save."""

    def test_formats_and_truncated_data(self):
        import struct
        import tempfile
        from unittest import mock

        with mock.patch.object(sys, "path", [ROOT] + sys.path):
            from apps.multifx import wavfile

        cases = ((1, 8, b"\x00\xff", [-32768, 32512]),
                 (1, 16, b"\x00\x80\xff\x7f", [-32768, 32767]),
                 (1, 24, b"\x00\x00\x80\x00\xff\x7f", [-32768, 32767]),
                 (1, 32, b"\x00\x00\x00\x80\x00\x00\xff\x7f", [-32768, 32767]),
                 (3, 32, struct.pack("<ff", -1.0, 1.0), [-32767, 32767]))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "take.wav")
            for tag, bits, data, expected in cases:
                for channels in (1, 2):
                    with self.subTest(bits=bits, tag=tag, channels=channels):
                        header = (b"RIFF" + struct.pack("<I", 36 + len(data)) +
                                  b"WAVEfmt " + struct.pack("<IHHIIHH", 16, tag, channels,
                                  48000, 48000 * channels * bits // 8,
                                  channels * bits // 8, bits) + b"data" +
                                  struct.pack("<I", len(data)))
                        with open(path, "wb") as f:
                            f.write(header + data)
                        rate, ch, original = wavfile.read(path)
                        self.assertEqual((rate, ch, list(original)), (48000, channels, expected))
            with open(path, "wb") as f:
                f.write(header + data[:-1])
            with self.assertRaisesRegex(ValueError, "truncated"):
                wavfile.read(path)


class MultiFXBeginTest(unittest.TestCase):
    """What the app does about its input when it opens."""

    def _begin(self, can_go_live, live_env=None):
        try:
            import lvgl  # noqa: F401
        except ImportError as e:
            if os.environ.get("MULTIFX_REQUIRE"):
                self.fail("no LVGL: %s" % e)
            self.skipTest("no LVGL for CPython: the input check did NOT run")
        for p in (ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)
        from types import SimpleNamespace
        from unittest import mock

        from apps.multifx import app

        a = object.__new__(app.App)
        a.scope = mock.Mock()
        a.browser = False
        a.can_go_live = can_go_live
        a.guitar = []
        a.all_effects = []
        a.engine = mock.Mock(master=0.8, input=None)
        a.engine.channels_before.return_value = 2
        a.status = mock.Mock()
        env = {k: v for k, v in os.environ.items() if k != "MULTIFX_LIVE"}
        if live_env:
            env["MULTIFX_LIVE"] = live_env
        screen = mock.Mock()
        a.output = SimpleNamespace(describe=lambda: "out")
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(app.ui, "Screen", return_value=screen), \
                mock.patch.object(app.App, "boards"), mock.patch.object(app.App, "open_midi"), \
                mock.patch.object(app.App, "_redraw"), mock.patch.object(app.App, "set_master"), \
                mock.patch.object(app.App, "go_live") as go_live:
            try:
                a.begin()
            finally:
                for p in (ROOT, os.path.join(ROOT, "lib")):
                    sys.path.remove(p)
        return a, screen, go_live

    def test_no_input_is_said_on_the_screen(self):
        a, screen, go_live = self._begin(False)
        said = "No audio input here: MultiFX plays a live input only"
        screen.show_no_input.assert_called_once_with(said)
        go_live.assert_not_called()

    def test_an_input_opens_without_any_setting(self):
        a, screen, go_live = self._begin(True)
        go_live.assert_called_once_with()
        screen.show_no_input.assert_not_called()


if __name__ == "__main__":
    unittest.main()
