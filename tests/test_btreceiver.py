# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run btreceiver_contract.py on CPython and on unix MicroPython.

Bluetooth Receiver's screen on a display with no window, against the app's
demo phone: pairing, connected, playing, paused and a track with no cover,
with its buttons and volume slider driven by touch. Then btreceiver_layout.py:
the screen at every display size, everything inside it. The symbols contract
opens the receiver with only LVGL's built-in fonts and symbols.

Each half needs LVGL, svgio, jpegio and multimer. A half whose interpreter
lacks them skips, loudly; ``BTRECEIVER_REQUIRE=1`` makes that a failure.

MicroPython comes from ``OMNIPYTHON_MICROPYTHON``, ``micropython`` on PATH, or
a ``bin/micropython`` in a folder above this one, and needs LVGL. With none,
its half is skipped loudly; ``OMNIPYTHON_REQUIRE_MICROPYTHON=1`` makes that a
failure.
"""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

TESTS = Path(__file__).resolve().parent
LIB = TESTS.parent / "lib"
CONTRACT = TESTS / "btreceiver_contract.py"
LAYOUT = TESTS / "btreceiver_layout.py"
SYMBOLS = TESTS / "btreceiver_symbols.py"


def _can_run(interpreter, modules="lvgl, svgio, jpegio, multimer"):
    """Whether *interpreter* has what the app's screen needs."""
    try:
        cmd = [interpreter, "-c", "import " + modules]
        return subprocess.run(cmd, capture_output=True, timeout=60, env=_env()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _micropython():
    """The first MicroPython that can import lvgl, or None."""
    candidates = []
    explicit = os.environ.get("OMNIPYTHON_MICROPYTHON")
    if explicit:
        candidates.append(explicit)
    found = shutil.which("micropython")
    if found:
        candidates.append(found)
    for parent in TESTS.parents:
        candidate = parent / "bin" / "micropython"
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            candidates.append(str(candidate))
    for candidate in candidates:
        if _can_run(candidate):
            return candidate
    return None


def _env():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(LIB), str(TESTS), env.get("PYTHONPATH", "")])
    env["MICROPYPATH"] = ":".join([str(LIB), str(TESTS), ".frozen"])
    return env


def _run(interpreter, script, *args):
    env = _env()
    return subprocess.run(
        [interpreter, str(script)] + list(args),
        cwd=str(TESTS),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


class _Contract:
    interpreter = None

    def setUp(self):
        if self.interpreter is None:
            message = ("no interpreter with lvgl, svgio, jpegio and multimer for this half: "
                       "the Bluetooth Receiver checks did NOT run here")
            if os.environ.get("BTRECEIVER_REQUIRE") == "1":
                self.fail(message)
            sys.stderr.write("\n*** " + message + " ***\n")
            self.skipTest(message)

    def contract(self, script=CONTRACT, *args):
        result = _run(self.interpreter, script, *args)
        return result, result.stdout + result.stderr

    def test_the_screen_follows_the_phone(self):
        result, out = self.contract()
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("ALL PASSED", out)

    def test_the_screen_fits_every_display(self):
        result, out = self.contract(LAYOUT)
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("ALL PASSED", out)

    def test_the_screen_draws_without_optional_fonts_or_renderers(self):
        self.draws("symbols", ("170x320", "240x320", "320x240", "480x320"))

    def test_small_calls_fit_with_icons(self):
        if not _can_run(self.interpreter, "icons, ttfio"):
            self.skipTest("icons and ttfio are unavailable on this interpreter")
        self.draws("icons", ("170x320", "240x320", "320x240"))

    def draws(self, mode, sizes):
        for size in sizes:
            with self.subTest(size=size):
                result, out = self.contract(SYMBOLS, size, mode)
                self.assertEqual(result.returncode, 0, out)
                self.assertIn("ALL PASSED", out)


class CPythonReceiver(_Contract, unittest.TestCase):
    interpreter = sys.executable if _can_run(sys.executable) else None


class MicroPythonReceiver(_Contract, unittest.TestCase):
    interpreter = _micropython()


class SpectrumFollow(unittest.TestCase):
    def test_follows_the_live_mix_without_taking_a_recorders_tap(self):
        import importlib.util

        quiet = object()
        pump = Mock()
        pump.owner.return_value = SimpleNamespace(format=pump.format)
        pump.format.return_value = None
        pump.tap.return_value = None
        meter = SimpleNamespace(source=quiet, view=SimpleNamespace(bands=16))

        def set_source(source):
            if meter.source is not quiet:
                meter.source.close()
            meter.source = source

        def levels(bands, rate, channels, tap=None):
            source = Mock(rate=rate, channels=channels)
            source.tap = tap if tap is not None else Mock()
            if tap is None:
                pump.tap.return_value = source.tap
                source.close.side_effect = lambda: setattr(pump.tap, "return_value", None)
            return source

        meter.set_source = set_source
        make_levels = Mock(side_effect=levels)
        display_drv = Mock()
        scope = Mock(rect=(0, 0, 800, 480))
        modules = {
            "lvgl": Mock(),
            "applibs.ui": SimpleNamespace(look=Mock()),
            "board_config": SimpleNamespace(display_drv=display_drv),
            "audiodev": SimpleNamespace(pump=pump),
            "spectrum": Mock(Quiet=quiet, meter=Mock(return_value=meter)),
            "spectrum.pump_levels": SimpleNamespace(TapLevels=make_levels),
        }
        spec = importlib.util.spec_from_file_location(
            "spectrum_app", TESTS.parent / "apps/spectrumanalyzer/__init__.py"
        )
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(app)
            app.main(scope)
            scope.after.call_args.args[1](None)
            follow = scope.every.call_args.args[1]
            self.assertIs(meter.source, quiet)
            make_levels.assert_not_called()

            pump.format.return_value = (44100, 2)
            follow()
            first = meter.source
            self.assertEqual((first.rate, first.channels), (44100, 2))
            follow()
            self.assertIs(meter.source, first)

            pump.format.return_value = (48000, 1)
            follow()
            first.close.assert_called_once()
            self.assertEqual((meter.source.rate, meter.source.channels), (48000, 1))
            self.assertIsNot(meter.source.tap, first.tap)
            pump.format.return_value = None
            follow()
            self.assertIs(meter.source, quiet)

            recorder = Mock()
            recorder.stats.return_value = (4,)  # two channels, 16 bits each
            pump.tap.return_value = recorder
            pump.format.return_value = (48000, 1)
            follow()
            self.assertIs(meter.source, quiet)
            self.assertIs(pump.tap.return_value, recorder)
            self.assertEqual(make_levels.call_count, 2)

            pump.format.return_value = (48000, 2)
            follow()
            self.assertIs(meter.source.tap, recorder)
