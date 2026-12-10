# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Stompbox's level meter, clip light and pedal chain (``stompbox_check.py``)
on CPython and unix MicroPython, then once per planted fault.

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
            exe = _find("OMNIPYTHON_MICROPYTHON", "micropython")
            if exe is None:
                message = "no micropython: Stompbox's meter check did NOT run on it"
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

    def test_plants_cpython(self):
        for plant in PLANTS:
            self._run("cpython", plant)

    def test_plants_micropython(self):
        for plant in PLANTS:
            self._run("micropython", plant)


if __name__ == "__main__":
    unittest.main()
