# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The second screen: `secondscreen_contract.py` on CPython and MicroPython,
and each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_secondscreen.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "secondscreen_contract.py"
PLANTS = ("no_cast_input", "board_not_back", "everything_on_tv", "delete_under_app", "parked_at_home", "keyboard_on_default", "browser_target", "still_not_resent", "home_on_tv", "home_not_told")


def _run(case, interpreter, plant=None):
    extra = {"SECONDSCREEN_PLANT": plant} if plant else None
    r = run([*interpreter, CONTRACT], timeout=120, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class SecondScreenCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("PLANTED " + plant, r.stdout)


class SecondScreenMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
