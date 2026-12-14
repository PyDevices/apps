# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui's shared widgets: `widgets_contract.py` on CPython and MicroPython, and
each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_widgets.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "widgets_contract.py"
PLANTS = (
    "silent_switch", "choice_keeps_open", "cancel_says_yes", "level_drops", "wave_tops_only", "spins_forever",
    "no_release", "no_subtitle", "ignores_disabled", "no_icon", "stale_dropdown", "menu_marks_first",
    "no_red_item", "menu_ignores_parent", "notice_ignores_parent", "always_cancel", "no_toast_detail", "toast_tap_does_nothing",
    "ignores_height", "unipolar", "text_takes_the_tap",
)


def _run(case, interpreter, plant=None):
    extra = {"WIDGETS_PLANT": plant} if plant else None
    r = run([*interpreter, CONTRACT], timeout=120, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class WidgetsCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class WidgetsMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
