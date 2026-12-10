# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run panel_contract.py on CPython and on unix MicroPython.

Each run builds the instrument panel (audioinstruments' panel_view.py) on a
display with no window and drives it the way a host, a sequencer and a hand
do. The panel file comes from ``AUDIOINSTRUMENTS_PANEL_DIR``, or else
``AUDIOINSTRUMENTS_DIR`` (a checkout's root). With neither these tests skip,
unless ``PANEL_REQUIRE=1`` makes that a failure. The planted run swaps in the
old panel's patch handling and must fail, which proves the patch-follow checks
can.

MicroPython comes from ``OMNIPYTHON_MICROPYTHON``, ``micropython`` on PATH,
or a ``bin/micropython`` in a folder above this one, and needs LVGL. With
none, its half is skipped loudly; ``OMNIPYTHON_REQUIRE_MICROPYTHON=1`` makes
that a failure.
"""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import unittest

TESTS = Path(__file__).resolve().parent
LIB = TESTS.parent / "lib"
CONTRACT = TESTS / "panel_contract.py"
DEMO = LIB / "applibs" / "ui" / "controls" / "examples" / "controls_demo" / "apps"
_CHECKOUT = os.environ.get("AUDIOINSTRUMENTS_PANEL_DIR") or os.environ.get("AUDIOINSTRUMENTS_DIR")
PANEL_LIB = Path(_CHECKOUT) / "lib" if _CHECKOUT else None


def _need_the_panel(test):
    if PANEL_LIB is None or not (PANEL_LIB / "audioinstruments" / "panel_view.py").is_file():
        message = "no checkout with lib/audioinstruments/panel_view.py: the panel checks did NOT run"
        if os.environ.get("PANEL_REQUIRE") == "1":
            test.fail(message)
        test.skipTest(message)


def _has_lvgl(interpreter):
    try:
        return subprocess.run([interpreter, "-c", "import lvgl"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _micropython():
    """The first MicroPython that can import lvgl, or None: a build without LVGL skips, loudly."""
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
        if _has_lvgl(candidate):
            return candidate
    return None


def _run(interpreter, *args):
    env = dict(os.environ)
    paths = [str(LIB), str(TESTS), str(PANEL_LIB)]
    env["PYTHONPATH"] = os.pathsep.join(paths + [env.get("PYTHONPATH", "")])
    env["MICROPYPATH"] = ":".join(paths + [".frozen"])
    return subprocess.run(
        [interpreter, str(CONTRACT)] + list(args),
        cwd=str(TESTS),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


class _Contract:
    interpreter = None

    def setUp(self):
        _need_the_panel(self)
        if self.interpreter is None:
            message = "no micropython binary with lvgl: the panel checks did NOT run on MicroPython"
            if os.environ.get("OMNIPYTHON_REQUIRE_MICROPYTHON") == "1":
                self.fail(message)
            sys.stderr.write("\n*** " + message + " ***\n")
            self.skipTest(message)

    def contract(self, *args):
        result = _run(self.interpreter, *args)
        return result, result.stdout + result.stderr

    def test_the_contract_holds_at_800x480(self):
        result, out = self.contract()
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("RESULT OK", out)

    def test_the_contract_holds_on_a_small_board(self):
        result, out = self.contract("480", "320")
        self.assertEqual(result.returncode, 0, out)

    def test_the_contract_holds_at_the_editors_largest(self):
        result, out = self.contract("1024", "600")
        self.assertEqual(result.returncode, 0, out)

    def test_the_panel_builds_on_a_160x128_screen_under_an_app_header(self):
        # What an app gets of a 160 x 128 display under a 64-pixel header.
        result, out = self.contract("160", "64", "--build-only")
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("BUILT 160x64", out)
        self.assertIn("RESULT OK", out)

    def test_the_old_patch_handling_fails_the_patch_follow_checks(self):
        result, out = self.contract("--plant")
        self.assertEqual(result.returncode, 1, out)
        self.assertIn("FAIL patch-only adapter: every encoder follows", out)
        self.assertIn("FAIL patch-only adapter: every ring follows", out)
        # Everything that isn't about following a patch still passes.
        failed = [line for line in out.splitlines() if line.startswith("FAIL ")]
        for line in failed:
            self.assertTrue("patch" in line, line)


class CPythonContract(_Contract, unittest.TestCase):
    interpreter = sys.executable


class MicroPythonContract(_Contract, unittest.TestCase):
    interpreter = _micropython()


class AppkitApp(unittest.TestCase):
    def setUp(self):
        _need_the_panel(self)

    def test_main_builds_on_the_scope_root_and_hands_back_its_close(self):
        code = (
            "import _headless, lvgl as lv\n"
            "_headless.display(800, 480)\n"
            "import controls_demo\n"
            "class Scope:\n"
            "    root = lv.screen_active()\n"
            "    closes = []\n"
            "    def adopt(self, obj, close=None):\n"
            "        self.closes.append(lambda: close(obj) if close else obj.delete())\n"
            "        return obj\n"
            "    def on_close(self, fn):\n"
            "        self.closes.insert(0, fn)\n"
            "scope = Scope()\n"
            "panel = controls_demo.main(scope)\n"
            "assert len(panel.encoders) == 16\n"
            "for close in scope.closes: close()\n"
            "assert scope.root.get_child_count() == 0, scope.root.get_child_count()\n"
            "assert panel._timer is None\n"
            "panel.delete()\n"
            "print('APP OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(LIB), str(TESTS), str(PANEL_LIB), str(DEMO), env.get("PYTHONPATH", "")])
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("APP OK", result.stdout, result.stdout + result.stderr)

    def test_on_a_desktop_one_wheel_moves_focus_and_the_other_turns(self):
        code = (
            "import sys, _headless, lvgl as lv\n"
            "_headless.display(800, 480)\n"
            "calls = []\n"
            "class Driver:\n"
            "    def set_wheel_mapping(self, **kw):\n"
            "        calls.append(kw)\n"
            "sys.modules['appdev.lvgl'] = Driver()\n"
            "lv.group_create().set_default()\n"
            "import controls_demo\n"
            "class Scope:\n"
            "    root = lv.screen_active()\n"
            "    closes = []\n"
            "    def adopt(self, obj, close=None):\n"
            "        self.closes.append(lambda: close(obj) if close else obj.delete())\n"
            "        return obj\n"
            "    def on_close(self, fn):\n"
            "        self.closes.insert(0, fn)\n"
            "scope = Scope()\n"
            "panel = controls_demo.main(scope)\n"
            "assert calls == [dict(adjust_axis='v', adjust_sign=1, navigate=True, navigate_sign=1)], calls\n"
            "assert panel.group.get_editing()\n"
            "for close in scope.closes: close()\n"
            "assert calls[-1]['navigate'] is False and calls[-1]['adjust_axis'] == 'v', calls\n"
            "print('WHEELS OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(LIB), str(TESTS), str(PANEL_LIB), str(DEMO), env.get("PYTHONPATH", "")])
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("WHEELS OK", result.stdout, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
