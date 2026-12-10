# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run chosen_camera_contract.py on CPython and on unix MicroPython.

The camera apps read a USB webcam or a medialink camera chosen under Camera
in Connections, the right way round. CPython needs LVGL, jpegio and
hostcamera (omnipython-desktop); MicroPython needs LVGL, jpegio and pixelops. A
half whose interpreter lacks them skips, loudly; ``CHOSEN_CAMERA_REQUIRE=1``
makes that a failure.

MicroPython comes from ``OMNIPYTHON_MICROPYTHON``, ``micropython`` on PATH,
or a ``bin/micropython`` in a folder above this one.

    python -m unittest tests.test_chosen_camera
"""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import unittest

TESTS = Path(__file__).resolve().parent
LIB = TESTS.parent / "lib"
CONTRACT = TESTS / "chosen_camera_contract.py"
NEEDS = {"cpython": "import lvgl, jpegio, hostcamera", "micropython": "import lvgl, jpegio, pixelops"}


def _env():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(LIB), env.get("PYTHONPATH", "")])
    env["MICROPYPATH"] = ":".join([str(LIB), str(TESTS), ".frozen"])
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    return env


def _can_run(interpreter, needs):
    try:
        cmd = [interpreter, "-c", needs]
        return subprocess.run(cmd, capture_output=True, timeout=60, env=_env()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _micropython():
    """The first MicroPython that has what the contract needs, or None."""
    candidates = [os.environ.get("OMNIPYTHON_MICROPYTHON"), shutil.which("micropython")]
    for parent in TESTS.parents:
        candidate = parent / "bin" / "micropython"
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            candidates.append(str(candidate))
    for candidate in candidates:
        if candidate and _can_run(candidate, NEEDS["micropython"]):
            return candidate
    return None


class _Contract:
    interpreter = None
    needs = ""

    def setUp(self):
        if self.interpreter is None:
            message = "no interpreter that can %r: the chosen-camera checks did NOT run here" % (self.needs,)
            if os.environ.get("CHOSEN_CAMERA_REQUIRE") == "1":
                self.fail(message)
            sys.stderr.write("\n*** " + message + " ***\n")
            self.skipTest(message)

    def test_the_chosen_camera_comes_out_the_right_way_round(self):
        result = subprocess.run([self.interpreter, str(CONTRACT)], cwd=str(TESTS), env=_env(),
                                capture_output=True, text=True, timeout=120)
        out = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, out)
        self.assertIn("ALL PASSED", out)


class CPythonChosenCamera(_Contract, unittest.TestCase):
    needs = NEEDS["cpython"]
    interpreter = sys.executable if _can_run(sys.executable, needs) else None


class MicroPythonChosenCamera(_Contract, unittest.TestCase):
    needs = NEEDS["micropython"]
    interpreter = _micropython()


if __name__ == "__main__":
    unittest.main()
