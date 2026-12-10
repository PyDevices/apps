# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Update says plainly what's offered and what changed, keeps the answer for a badge, and fits a watch and a panel.

The kept answer and the pre-release switch run against a stand-in omip in a
scratch data root. The screen runs in a child process on CPython with LVGL
and no window, at a round 240-pixel watch, a small panel and a 1024 x 600
panel, and skips where LVGL isn't there.
"""

from pathlib import Path
import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from _harness import ICONS_LIB, OMNIPYTHON_LIB

ROOT = Path(__file__).resolve().parents[2]
# lib/ ahead of tests/, whose applibs.app folder would hide the real one, then
# omnipython's multimer, omip and icons.
PATHS = [str(ROOT / "lib"), str(ROOT)] + [str(p) for p in (OMNIPYTHON_LIB, ICONS_LIB) if p]
sys.path[:0] = PATHS

ROWS = [
    ("bledev", "0.1.0", "0.1.1", False),
    ("omnipython", "0.9.1", "0.9.2", True),
]


class _Omip:
    """omip as `applibs.app.updates` calls it: outdated() gives ROWS, and says what it was asked."""

    def __init__(self):
        self.asked = []

    def outdated(self, pre=False, prompt=True):
        self.asked.append((pre, prompt))
        return list(ROWS)


class KeptAnswer(unittest.TestCase):
    def setUp(self):
        try:
            from applibs.app import data
        except ImportError as e:
            self.skipTest("applibs.app needs %s, which this Python hasn't got" % e.name)

        self.scratch = tempfile.mkdtemp(prefix="update-test-")
        self.addCleanup(shutil.rmtree, self.scratch, True)
        saved = data.root()
        data.set_root(self.scratch)
        self.addCleanup(data.set_root, saved)
        self.omip = _Omip()
        sys.modules["omip"] = self.omip
        self.addCleanup(sys.modules.pop, "omip", None)
        from applibs.app import settings, updates

        settings._settings = None
        self.addCleanup(setattr, settings, "_settings", None)
        self.updates = importlib.reload(updates)

    def test_finals_only_until_the_switch_is_on(self):
        self.assertFalse(self.updates.pre())
        self.updates.check()
        self.updates.set_pre(True)
        self.assertTrue(self.updates.pre())
        self.updates.check()
        self.assertEqual(self.omip.asked, [(False, False), (True, False)])

    def test_the_answer_is_kept_with_its_time(self):
        self.assertIsNone(self.updates.cached())
        self.assertEqual(self.updates.check(), ROWS)
        kept = self.updates.cached()
        self.assertEqual(kept["outdated"], [list(r) for r in ROWS])
        self.assertFalse(kept["pre"])
        self.assertGreater(kept["time"], 0)

    def test_an_updated_package_leaves_the_answer(self):
        self.updates.check()
        self.updates.drop(["bledev"])
        self.assertEqual(self.updates.cached()["outdated"], [list(ROWS[1])])


class Words(unittest.TestCase):
    def setUp(self):
        try:
            import apps.update as app
        except ImportError as e:
            self.skipTest("the app needs %s, which this Python hasn't got" % e.name)
        self.app = app

    def test_a_row_is_the_package_and_its_two_versions(self):
        arrow = self.app.ARROW
        self.assertEqual(self.app.row_text(("omnipython", "0.9.1", "0.9.2", True)), "omnipython 0.9.1 %s 0.9.2" % arrow)
        self.assertEqual(self.app.row_text(("bledev", "0.1.0", "0.1.1", False)), "bledev 0.1.0 %s 0.1.1" % arrow)

    def test_each_row_goes_under_the_heading_that_says_what_it_needs(self):
        why = "needs endpointkit 0.9.1.dev6 or newer, and the firmware's is 0.8.2"
        self.assertEqual(self.app.group(("bledev", "0.1.0", "0.1.1", False)), "update")
        self.assertEqual(self.app.group(("omnipython", "0.9.1", "0.9.2", True)), "firmware")
        # A release the firmware's endpointkit can't run waits, and is never ticked.
        self.assertEqual(self.app.group(("applibs.app", "0.2.1.dev3", "0.2.1.dev4", why)), "waits")
        self.assertIn("firmware", self.app.HEADINGS["firmware"])

    def test_what_changed_is_a_line_a_package(self):
        changed = [("bledev", "0.1.0", "0.1.1", False), ("aioble", None, "1.0", False)]
        self.assertEqual(self.app.changed_text(changed), "bledev 0.1.0, now 0.1.1\naioble 1.0, added")

    def test_a_computer_is_sent_to_pip(self):
        self.assertIn(self.app.PIP, self.app.can_update())


CHILD = r"""
import sys, types
root = %(root)r
sys.path[:0] = %(paths)r
import lvgl as lv
try:
    import omip
except ImportError:
    # The layout never calls omip, which comes with the firmware.
    sys.modules["omip"] = types.ModuleType("omip")
sys.path.insert(0, root + "/tests")
import _headless
sys.path.remove(root + "/tests")  # its applibs.app folder would hide the real one
W, H, ROUND = %(w)d, %(h)d, %(round)r
_headless.display(W, H)
sys.modules["board_config"] = types.SimpleNamespace(display_drv=types.SimpleNamespace(width=W, height=H, round=ROUND))
import apps.update as update

class Scope:
    def __init__(self, root):
        self.root, self.size, self.rect = root, (W, H), (0, 0, W, H)
        self.status = lv.label(lv.obj(None))  # the status bar's, off this screen

screen = lv.obj(None)
lv.screen_load(screen)
scope = Scope(screen)
s = update.Screen(scope, False)
noop = lambda *a: None
LONG = [
    ("usb-device-keyboard", "0.1.1.dev3", "0.1.2", False),
    ("omnipython", "0.9.1", "0.9.2", True),
    ("applibs.app", "0.2.1.dev3", "0.2.1.dev4", "needs endpointkit 0.9.1.dev6 or newer, and the firmware's is 0.8.2"),
    ("touchkit", "0.2.1.dev3", "0.2.1.dev4", "needs endpointkit 0.9.1.dev6 or newer, and the firmware's is 0.8.2"),
    ("app-medialink_surveillance_camera", "0.2.1.dev4", "0.2.2", False),
] + [("lib%%d" %% i, "1.0", "1.1", False) for i in range(8)]

def walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if not c.has_flag(lv.obj.FLAG.HIDDEN):
            yield c
            yield from walk(c)

def box(obj):
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2, a.y2

bad = []
def look(state):
    screen.update_layout()
    _headless.refresh()
    cx1, cy1, cx2, cy2 = box(s.col)
    for c in walk(s.col):
        x1, y1, x2, y2 = box(c)
        if x1 < cx1 - 1 or x2 > cx2 + 1:
            bad.append("%%s: %%r runs off the side (%%d-%%d of %%d-%%d)" %% (state, getattr(c, "get_text", lambda: "")(), x1, x2, cx1, cx2))
    if not s.button.has_flag(lv.obj.FLAG.HIDDEN):
        bx1, by1, bx2, by2 = box(s.button)
        if bx1 < 0 or by1 < 0 or bx2 >= W or by2 >= H:
            bad.append("%%s: the button is off the screen" %% state)
        if by1 <= cy2:
            bad.append("%%s: the button is over the list" %% state)
        if ROUND:
            r = W / 2
            for x, y in ((bx1, by1), (bx2, by1), (bx1, by2), (bx2, by2)):
                if ((x + 0.5 - r) ** 2 + (y + 0.5 - r) ** 2) ** 0.5 > r + 1:
                    bad.append("%%s: the button is outside the circle" %% state)
                    break

s.busy("Asking for newer releases...", "checking")
look("checking")
s.show(LONG, noop, noop)
look("the list")
assert s.button_label.get_text() == "Update 10", s.button_label.get_text()
s.boxes[0][0].remove_state(lv.STATE.CHECKED)
s.boxes[0][0].send_event(lv.EVENT.VALUE_CHANGED, None)
assert s.button_label.get_text() == "Update 9", s.button_label.get_text()
texts = [c.get_text() for c in walk(s.list) if hasattr(c, "get_text")]
heads = [t for t in texts if t in update.HEADINGS.values()]
assert heads == [update.HEADINGS[k] for k in ("update", "firmware", "waits")], heads
assert not [t for t in texts if "is out" in t], texts
assert len([t for t in texts if t.startswith("needs endpointkit")]) == 1, texts
s.show([LONG[1], LONG[2], LONG[3]], noop, noop)
look("firmware only")
assert s.button_label.get_text() == "Check again", "nothing to tick, so nothing to update"
s.done([(n, h, v, False) for n, h, v, f in LONG if not f], True, noop)
look("done")
s.failed("Not updated.", OSError("Not enough room in /lib: the new copies download beside the 120 KB of files they replace, and 80 KB is free"), noop)
look("failed")
print("\n".join(bad))
sys.stdout.flush()
import os
os._exit(1 if bad else 0)
"""


class Layout(unittest.TestCase):
    def test_everything_fits_from_a_watch_to_a_panel(self):
        for w, h, round_ in ((240, 240, True), (240, 240, False), (320, 188, False), (480, 272, False), (1024, 560, False)):
            with self.subTest(size="%dx%d%s" % (w, h, " round" if round_ else "")):
                code = CHILD % {"root": str(ROOT), "paths": PATHS, "w": w, "h": h, "round": round_}
                r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
                if "No module named 'lvgl'" in r.stderr:
                    self.skipTest("no LVGL in this Python")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
