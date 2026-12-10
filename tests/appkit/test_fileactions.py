# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's file actions: `fileactions_checks.py` on CPython and MicroPython,
and each of its plants failing it.

    python -m unittest discover -s tests/appkit -p test_fileactions.py

It needs LVGL on the interpreter; without it it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CHECKS = TESTS / "fileactions_checks.py"
PLANTS = ("takes_everything", "registers_twice", "deaf_button", "keeps_listening")


def _run(case, interpreter, plant=None):
    extra = {"FILEACTIONS_PLANT": plant} if plant else None
    r = run([*interpreter, CHECKS], timeout=60, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class FileActionsCPython(unittest.TestCase):
    def test_the_checks_pass(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_them(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertIn("PLANTED " + plant, r.stdout)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class FileActionsMicroPython(unittest.TestCase):
    def test_the_checks_pass(self):
        r = _run(self, [need_micropython(self)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_them(self):
        interpreter = need_micropython(self)
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [interpreter], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
