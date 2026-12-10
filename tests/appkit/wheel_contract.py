# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui's wheel on real LVGL with no window: the plain wheel, and Eye
Camera's menu drawn on it.

The plain wheel is turned by code, by keys and by taps, and each check reads
which item is in the middle and what its host was told. Eye Camera's menu is
stepped the way its buttons step it, and must still name the mode it stops
on and grow that icon. Watch's wheel has its own checks in
``watch_contract.py``.

    python tests/appkit/wheel_contract.py
    micropython tests/appkit/wheel_contract.py

``WHEEL_PLANT=<name>`` breaks the wheel one way from `PLANTS`, and the checks
must then fail. Exits 1 if a check fails, 2 if something it needs isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
# lib first: tests/appkit would hide the real applibs.app.
sys.path[:0] = [_join(_ROOT, "lib"), _TESTS]

try:
    import lvgl as lv
except ImportError as e:
    print("can't run the wheel checks:", e)
    sys.exit(2)

import _headless
from applibs.ui import wheel as W

# Eye Camera's package pulls in its board, and its menu needs only the two
# files beside it: they run from a package of their own in the test folder,
# and draw the real images.
_eye = _join(os.getenv("APPKIT_TEST_DIR") or "/tmp", "wheel_eyecam")
for _d in (_eye, _join(_eye, "eyecam")):
    try:
        os.mkdir(_d)
    except OSError:
        pass
for _name in ("__init__.py", "wheel.py", "assets.py"):
    with open(_join(_eye, "eyecam", _name), "w") as _f:
        if _name != "__init__.py":
            with open(_join(_ROOT, "apps", "eyecam", _name)) as _src:
                _f.write(_src.read())
sys.path.insert(0, _eye)
from eyecam import assets as _assets  # noqa: E402
from eyecam import wheel as E  # noqa: E402

_assets._here = _join(_ROOT, "apps", "eyecam")

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAIL", what)


# -- plants: each must make a check fail -------------------------------------


def _plant_keys_deaf():
    # Keys do nothing.
    W.Wheel._key = lambda self, e: None


def _plant_tap_opens_any():
    # A tap opens whatever it lands on, middle or not.
    W.Wheel._tapped = lambda self, i: self.open(i)


def _plant_never_settles():
    # The wheel stops without telling anyone where.
    W.Wheel._settled = lambda self: self.arrange()


def _plant_eye_flat():
    # Eye Camera's middle icon stays the size of the rest.
    E.Wheel._grow = E.Wheel._reset


PLANTS = {
    "keys_deaf": _plant_keys_deaf,
    "tap_opens_any": _plant_tap_opens_any,
    "never_settles": _plant_never_settles,
    "eye_flat": _plant_eye_flat,
}
plant = os.getenv("WHEEL_PLANT")
if plant:
    PLANTS[plant]()

SIZE = 240
_headless.display(SIZE, SIZE)
scr = lv.screen_active()


def settle(ms=1000):
    for _ in range(ms // 20):
        _headless.advance(20)


class Key:
    def __init__(self, key):
        self.key = key

    def get_key(self):
        return self.key


# -- the plain wheel ---------------------------------------------------------

opened, selects, settles = [], [], []


class Plain(W.Wheel):
    def __init__(self):
        super().__init__(scr, SIZE, SIZE, 7, lambda item, i: lv.label(item).set_text("item %d" % i),
                         opened.append, slot=48)
        self.on_select = selects.append
        self.start(2)

    def settled(self, i):
        settles.append(i)


w = Plain()
settle()
check(w.selected == 2 and w.middle() == 2, "start puts its item in the middle: %r" % (w.selected,))

w.turn(1)
settle()
check(w.selected == 3 and w.middle() == 3, "turn brings the next item to the middle: %r" % (w.selected,))
check(3 in selects, "the host hears which item came to the middle: %r" % (selects,))
check(settles and settles[-1] == 3, "the host hears where the wheel stopped: %r" % (settles,))

w._key(Key(lv.KEY.DOWN))
settle()
check(w.selected == 4, "the down key turns it on: %r" % (w.selected,))
w._key(Key(lv.KEY.UP))
w._key(Key(lv.KEY.UP))
settle()
check(w.selected == 2, "the up key turns it back: %r" % (w.selected,))
w._key(Key(lv.KEY.ENTER))
check(opened == [2], "enter opens the middle item: %r" % (opened,))

del opened[:]
w.items[5].send_event(lv.EVENT.CLICKED, None)
settle()
check(opened == [] and w.selected == 5, "a tap off the middle brings that item there: %r %r" % (opened, w.selected))
w.items[5].send_event(lv.EVENT.CLICKED, None)
check(opened == [5], "a tap on the middle item opens it: %r" % (opened,))

w.turn(-99)
settle()
check(w.selected == 0, "turning past the end stops at the first: %r" % (w.selected,))
w.cont.delete()

# -- Eye Camera's menu -------------------------------------------------------

eye = E.Wheel(scr)
settle()
check(eye.chosen() == E.NAMES[0], "Eye Camera starts on its camera: %r" % (eye.chosen(),))
check(not eye.scrolling, "and isn't scrolling")
eye.step(-40)
settle()
check(eye.chosen() == E.NAMES[1], "a step down chooses the next mode: %r" % (eye.chosen(),))
check(eye.info.get_text() == E.NAMES[1], "its name is shown: %r" % (eye.info.get_text(),))
check(not eye.scrolling, "the step has settled")
ws = [b.get_width() for b in eye.items]
check(ws[1] > max(ws[:1] + ws[2:]), "the chosen mode's icon is the large one: %r" % (ws,))
eye.step(40)
settle()
check(eye.chosen() == E.NAMES[0], "a step up goes back: %r" % (eye.chosen(),))

if failures:
    print("%d of %d checks failed" % (len(failures), checks[0]))
    sys.exit(1)
print("ALL PASSED (%d checks)" % checks[0])
