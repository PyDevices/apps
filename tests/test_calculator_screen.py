# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Calculator app's screen, drawn with no window: the size rules, the
memory and history kept in a file, and every label inside the screen.

Runs in a child process on CPython with LVGL; it skips where LVGL isn't there.
"""

from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent

CHILD = r"""
import os, sys, types, tempfile
root = %(root)r
sys.path[:0] = [root + "/lib", root + "/tests", root]
import lvgl as lv
import _headless
W, H = %(w)d, %(h)d
_headless.display(W, H)
from apps import calculator as app
from apps.calculator import engine

def walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        yield c
        yield from walk(c)

def labels(root, only_shown=True):
    out = []
    for c in walk(root):
        if c.check_type(lv.label_class) and c.get_text():
            c.update_layout()
            a = lv.area_t()
            c.get_coords(a)
            out.append((c.get_text(), a.x1, a.y1, a.x2, a.y2))
    return out

bad = []
screen_obj = lv.obj(None)
lv.screen_load(screen_obj)
path = tempfile.mktemp(suffix=".json")
tier = engine.tier(W, H)
screen = app.Screen(screen_obj, W, H, modes=tier == "full", path=path)
for k in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "1", "2", "3", "4", "5", "6", "7"):
    screen.press(k)
screen.press("history")
screen.press("history")
for seq in (("MS",), ("C", "5", "+", "3", "="), ("1", "/", "0", "=")):
    for k in seq:
        screen.press(k)
    _headless.advance(20)
    for text, x1, y1, x2, y2 in labels(screen.root):
        if x1 < 0 or y1 < 0 or x2 >= W or y2 >= H:
            bad.append("%%r outside the screen at %%d,%%d-%%d,%%d after %%s" %% (text, x1, y1, x2, y2, seq))
if screen.modes:
    screen.press("mode standard")
    if screen.menu is None:
        bad.append("the mode menu didn't open")
    screen.press("mode standard")
    if screen.menu is not None:
        bad.append("the mode menu didn't close")
else:
    if hasattr(screen, "burger"):
        bad.append("a mode button on a small screen")
screen.press("C")
screen.press("5")
screen.press("=")
# What was kept comes back in a new screen: memory and history.
again = app.Screen(lv.obj(None), W, H, modes=False, path=path)
if not again.calc.has_memory:
    bad.append("memory wasn't kept")
if again.calc.history[-1:] != [("5 =", "5")] and again.calc.history[-2:-1] != [("5 + 3 =", "8")]:
    bad.append("history wasn't kept: %%r" %% (again.calc.history,))
if os.path.exists(path):
    os.remove(path)
# A keyboard.
screen.press_name("backspace")
if app.key_name(lv.KEY.ENTER) != "enter" or app.key_name(ord("7")) != "7" or app.key_name(0x12) != "ctrl+r":
    bad.append("key_name")
print("\n".join(bad), flush=True)
os._exit(1 if bad else 0)
"""

TOO_SMALL = r"""
import sys, types
root = %(root)r
sys.path[:0] = [root + "/lib", root + "/tests", root]
import lvgl as lv
import _headless
_headless.display(%(w)d, %(h)d)
sys.modules["applibs.app.shell"] = types.SimpleNamespace(is_round=lambda: False, ROUND_MARGIN=0)
from apps import calculator as app

scr = lv.obj(None)
lv.screen_load(scr)
scope = types.SimpleNamespace(root=scr, size=(%(w)d, %(h)d), rect=(0, 0), name="calculator", status=None,
                              data_dir="/nonexistent", launcher=None)
app.main(scope)
texts = []
def walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.check_type(lv.label_class):
            texts.append(c.get_text())
        walk(c)
walk(scr)
print(texts, flush=True)
import os
os._exit(0 if any("320 by 240" in t for t in texts) and not any(t == "=" for t in texts) else 1)
"""


def _run(code, **kw):
    r = subprocess.run([sys.executable, "-c", code % dict(root=str(ROOT), **kw)], capture_output=True, text=True, timeout=120)
    if "No module named 'lvgl'" in r.stderr:
        raise unittest.SkipTest("no LVGL")
    return r


class CalculatorScreenTest(unittest.TestCase):
    def test_screen_fits_and_keeps_its_memory(self):
        for w, h in ((320, 240), (480, 320), (360, 640), (1024, 600)):
            with self.subTest(size="%dx%d" % (w, h)):
                r = _run(CHILD, w=w, h=h)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_display_under_320_by_240_gets_a_message(self):
        for w, h in ((240, 240), (320, 200), (160, 128)):
            with self.subTest(size="%dx%d" % (w, h)):
                r = _run(TOO_SMALL, w=w, h=h)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
