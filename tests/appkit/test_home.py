# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home and the board's own apps: `home_contract.py` on CPython and MicroPython, and
each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_home.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "home_contract.py"
SMALL_CONTRACT = TESTS / "small_screen_contract.py"
PLANTS = ("landscape_everywhere", "tall_tabs", "home_word", "name_not_saved", "no_category", "why_unsaid",
          "one_line", "every_space", "small_icon", "big_everywhere",
          "one_page", "dots_always", "no_page_swipe", "stuck_on_pages", "round_one_page", "clock_unsaved", "no_audio_out")


def _run(case, interpreter, plant=None, contract=CONTRACT, size=None, round_screen=True):
    extra = {"HOME_PLANT": plant} if plant else {}
    if size:
        extra["SMALL_SCREEN_SIZE"] = size
    if not round_screen:
        extra["SMALL_SCREEN_ROUND"] = "0"
    r = run([*interpreter, contract], timeout=120, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


def _screen_sizes(case, interpreter):
    cases = (
        ("240x240", True),
        ("240x240", False),
        ("240x320", True),
        ("320x170", True),
        ("320x240", True),
        ("480x336", True),
        ("480x480", True),
        ("480x480", False),
        ("640x360", True),
        ("800x480", True),
    )
    for size, rnd in cases:
        with case.subTest(size=size, round=rnd):
            r = _run(case, interpreter, contract=SMALL_CONTRACT, size=size, round_screen=rnd)
            case.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class HomeCPython(unittest.TestCase):
    def test_screen_sizes(self):
        _screen_sizes(self, [sys.executable])

    def test_narrow_screen(self):
        r = _run(self, [sys.executable], contract=SMALL_CONTRACT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class HomeMicroPython(unittest.TestCase):
    def test_screen_sizes(self):
        _screen_sizes(self, [need_micropython(self), "-X", "heapsize=16M"])

    def test_narrow_screen(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"], contract=SMALL_CONTRACT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
