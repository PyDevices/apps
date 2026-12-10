# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui.look.status on a round screen: with no status bar line of its own to
give, the label it makes sits inside the circle.

Runs in a child process on CPython with LVGL and no window; it skips where
LVGL isn't there.
"""

from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent

CHILD = r"""
import sys, types
sys.path[:0] = [%(lib)r, %(tests)r]
import lvgl as lv
import _headless
size = %(size)d
_headless.display(size, size)
sys.modules["board_config"] = types.SimpleNamespace(display_drv=type("D", (), {"round": %(round)r})())
from applibs.ui import look as ui

scr = lv.obj(lv.screen_active())
scr.set_size(size, size)
scope = types.SimpleNamespace(root=scr, size=(size, size))
lbl = ui.status(scope)
lbl.set_text("no audio out")
scr.update_layout()
a = lv.area_t()
lbl.get_coords(a)
r = size / 2
corners = [(a.x1, a.y1), (a.x2, a.y1), (a.x1, a.y2), (a.x2, a.y2)]
print(max(((x - r) ** 2 + (y - r) ** 2) ** 0.5 for x, y in corners) / r)
"""


def _farthest(size, round_):
    code = CHILD % {"lib": str(ROOT / "lib"), "tests": str(ROOT / "tests"), "size": size, "round": round_}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        if "No module named" in r.stderr:
            raise unittest.SkipTest(r.stderr.strip().splitlines()[-1])
        raise AssertionError(r.stderr)
    return float(r.stdout.strip().splitlines()[-1])


class RoundStatusTest(unittest.TestCase):
    def test_the_label_is_inside_the_circle_on_a_round_screen(self):
        for size in (240, 480):
            with self.subTest(size=size):
                self.assertLessEqual(_farthest(size, True), 1.0)

    def test_a_square_screen_keeps_it_at_the_top_right(self):
        self.assertGreater(_farthest(480, False), 1.0)  # the corner, outside a circle


if __name__ == "__main__":
    unittest.main()
