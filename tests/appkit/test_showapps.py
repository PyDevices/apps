# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show apps: `showapps_contract.py` on CPython and MicroPython, on a watch's
240 pixels, the default 800 and a 1024 pixel panel, and each plant in its
``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_showapps.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "showapps_contract.py"
PLANTS = ("home_ignores", "not_saved", "own_order", "hides_anything", "reason_lost", "wide_rows", "stays_flipped")
SIZES = ("240x240", "800x480", "1024x600")


def _run(case, interpreter, plant=None, size=None):
    extra = {}
    if plant:
        extra["SHOWAPPS_PLANT"] = plant
    if size:
        extra["SHOWAPPS_SIZE"] = size
    r = run([*interpreter, CONTRACT], timeout=180, extra_env=extra or None)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class ShowAppsCPython(unittest.TestCase):
    def test_the_contract_holds_at_each_size(self):
        for size in SIZES:
            with self.subTest(size=size):
                r = _run(self, [sys.executable], size=size)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class ShowAppsMicroPython(unittest.TestCase):
    def test_the_contract_holds_on_a_watch_and_a_panel(self):
        for size in ("240x240", "1024x600"):
            with self.subTest(size=size):
                r = _run(self, [need_micropython(self)], size=size)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
