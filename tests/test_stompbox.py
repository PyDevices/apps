# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Stompbox's level meter, clip light and pedal chain (``stompbox_check.py``)
on CPython and unix MicroPython, then once per planted fault. CircuitPython
checks playback without a pump.

    python -m unittest tests.test_stompbox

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
CHECK = str(TESTS / "stompbox_check.py")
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


class StompboxMeterTest(unittest.TestCase):
    def _run(self, kind, plant=None):
        env = dict(os.environ)
        if kind == "cpython":
            env["PYTHONPATH"] = os.pathsep.join([ROOT] + audio_libs() + OMNI + [env.get("PYTHONPATH", "")])
            cmd = [sys.executable, CHECK]
        else:
            exe = _find("OMNIPYTHON_" + kind.upper(), kind)
            if exe is None:
                message = f"no {kind}: Stompbox's meter check did NOT run on it"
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


class StompboxUsbTest(unittest.TestCase):
    def test_live_matches_the_chain_used_for_timing(self):
        from types import SimpleNamespace
        from unittest import mock

        with mock.patch.object(sys, "path", [ROOT] + OMNI + sys.path):
            from apps.stompbox import inputs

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


class StompboxNoSpeakerTest(unittest.TestCase):
    """A board with no speaker gets a screen saying so, not a trip back Home."""

    def test_no_speaker_is_said(self):
        try:
            import lvgl  # noqa: F401
        except ImportError as e:
            if os.environ.get("STOMPBOX_REQUIRE"):
                self.fail("no LVGL: %s" % e)
            self.skipTest("no LVGL for CPython: the no-speaker check did NOT run")
        for p in (ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)  # lib/ first: tests/appkit would hide the real one
        from types import SimpleNamespace
        from unittest import mock

        from apps.stompbox import app

        # A routed audio_out with nowhere to play raises OSError; a board
        # without any audio transport, ImportError from audiodev.auto.
        for exc in (OSError("this board has no speaker of its own: choose one under Audio out"),
                    ImportError("no usable audio transport")):
            said = []

            def no_speaker(scope, exc=exc):
                raise exc

            with mock.patch.object(app, "App", no_speaker), \
                    mock.patch.object(app.places, "hold", lambda scope: None), \
                    mock.patch.object(app.look, "missing", lambda scope, short, text: said.append(short)):
                app.start(SimpleNamespace(on_close=lambda fn: None))  # raised before
            self.assertEqual(said, ["missing: speaker"], type(exc).__name__)
            self.assertIsNone(app.current)


if __name__ == "__main__":
    unittest.main()
