# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split's surfaces: `split_surfaces_contract.py` on CPython and MicroPython,
and each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_split_surfaces.py

It needs LVGL on the interpreter, and a midiports that takes backends;
without them, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "split_surfaces_contract.py"
PLANTS = ("keys_reach_surface", "pad_types_nothing", "split_key_ignored", "midi_not_chosen", "midi_choice_kept",
          "midi_follow_ignored", "own_before_main", "own_left_open", "tv_stays_default")


def _run(case, interpreter, plant=None):
    extra = {"SURFACES_PLANT": plant} if plant else None
    r = run([*interpreter, CONTRACT], timeout=120, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class SurfacesCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("PLANTED " + plant, r.stdout)


class SurfacesMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
