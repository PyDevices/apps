# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Clock's face fills the screen, whatever its shape, on real LVGL with no
window.

The hybrid face draws in a centred square, with its background reaching
every edge. The analog faces use the entire display. Tap to check the app
wheel and swipe through every face.

    CLOCK_W=320 CLOCK_H=170 python tests/appkit/clock_fill_contract.py

``CLOCK_ROUND=1`` makes the screen round (W and H then match).
``CLOCK_SHOTS=<folder>`` saves each face as a raw RGB565 frame.
``CLOCK_PLANT=square`` leaves the background on the square, and the checks
must then fail. Exits 1 if a check fails, 2 if something it needs isn't
there.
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
sys.path.insert(0, _HERE)
import _omnilib  # noqa: E402

_LIB = _omnilib.find(_ROOT)
_OMNI = _up(_LIB)
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS, _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name == "cpython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))
sys.path[:0] = _PATHS

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
    from endpointkit import fake
except ImportError as e:
    print("can't run the Clock fill checks:", e)
    sys.exit(2)

import _headless  # noqa: E402

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


W = int(os.getenv("CLOCK_W", "320"))
H = int(os.getenv("CLOCK_H", "170"))
ROUND = os.getenv("CLOCK_ROUND") == "1"
SHOTS = os.getenv("CLOCK_SHOTS")
SIDE = min(W, H)


class _Board:
    PERIPHERALS = frozenset()
    display_drv = type("drv", (), {"round": ROUND, "width": W, "height": H})()


sys.modules["board_config"] = _Board()
_headless.display(W, H)
_headless.pointer()

from applibs.app import connections  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app.shell import fits_home  # noqa: E402
from appdev import App  # noqa: E402
from applibs.app import boardshell as touch  # noqa: E402

connections.register = lambda registry=None: []
fake.bench(endpointkit.registry, delay=1)

check(not fits_home(), "a %d by %d screen opens on Clock" % (W, H))

la = L.Launcher(App.current() or App())
la.scan(_join(_ROOT, "apps"))
from applibs.app import _use_home

_use_home(la)

import apps.clock as clock_app  # noqa: E402
from apps.clock import faces, home  # noqa: E402

plant = os.getenv("CLOCK_PLANT")
if plant == "square":
    # The face's background stays on its square, with black beyond it.
    clock_app.fill_behind = lambda view, dial: None
elif plant:
    print("no such plant:", plant)
    sys.exit(2)


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def coords(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2 - a.x1 + 1, a.y2 - a.y1 + 1


def drag(x0, y0, x1, y1):
    n = 12
    _headless.touch(x0, y0, True, 20)
    for k in range(1, n + 1):
        _headless.touch(x0 + (x1 - x0) * k // n, y0 + (y1 - y0) * k // n, True, 15)
    _headless.touch(x1, y1, False, 20)
    settle(1000)


def pixel(x, y):
    frame = _headless._state["frame"]
    i = 2 * (y * W + x)
    return frame[i] | frame[i + 1] << 8


L.restart_into = lambda name, count=1: (_ for _ in ()).throw(OSError("no restarts in these checks"))

shell = touch.TouchShell(la)
la.shell = shell
la.boot("clock")
settle(600)
check(la.current == "clock", "Clock is the home screen: %r" % (la.current,))

face_view = la.scope.root.get_child(0)
dial = face_view.get_child(0)
x0, y0 = (W - SIDE) // 2, (H - SIDE) // 2
# Just inside the face's square, at its corner: the face's own background.
inside = (x0 + 1, y0 + 1)
# Past the square: the screen's corners, and the middle of each band.
if W > H:
    beyond = [(0, 0), (W - 1, H - 1), (x0 // 2, H // 2), (W - 1 - x0 // 2, H // 2)]
elif H > W:
    beyond = [(0, 0), (W - 1, H - 1), (W // 2, y0 // 2), (W // 2, H - 1 - y0 // 2)]
else:
    beyond = [(0, 0), (W - 1, H - 1)]

_headless.touch(W // 2, H // 2, True, 50)
_headless.touch(W // 2, H // 2, False, 50)
settle()
wheel_view = la.scope.root.get_child(1)
check(not wheel_view.has_flag(lv.obj.FLAG.HIDDEN), "tap opens the app wheel")
wheels = [wheel_view.get_child(i) for i in range(wheel_view.get_child_count())]
wheel = next((obj for obj in wheels if obj.get_scroll_dir() == lv.DIR.VER), None)
apps = home.in_order(la.info, ("clock",))
check(wheel is not None and wheel.get_child_count() == len(apps),
      "the wheel leaves out Clock itself")
if SHOTS:
    _headless.refresh()
    _headless.save_raw(_join(SHOTS, "wheel.raw"), W, H)
requested = []
la.request = requested.append
drag(W * 3 // 4, H // 2, W // 4, H // 2)
check(wheel_view.has_flag(lv.obj.FLAG.HIDDEN) and not requested,
      "a sideways swipe closes the wheel without opening an app")

count = len(faces.names())
for turn in range(count):
    _headless.refresh()
    expected = (x0, y0, SIDE, SIDE) if not turn or ROUND else (0, 0, W, H)
    check(coords(dial) == expected,
          "face %d uses %r: %r" % (turn, expected, coords(dial)))
    want = pixel(*inside)
    got = [pixel(x, y) for x, y in beyond]
    check(all(p == want for p in got),
          "face %d's background reaches the edges: %04x inside, %s beyond"
          % (turn, want, " ".join("%04x" % p for p in got)))
    if SHOTS:
        _headless.save_raw(_join(SHOTS, "face%d.raw" % turn), W, H)
    # A swipe left turns to the next face.
    drag(W * 3 // 4, H // 2, W // 4, H // 2)

_headless.refresh()
check(faces.names().index(faces.load(la.scope, faces.DEFAULT)) == 0,
      "%d swipes went round every face and back to the first" % count)

if la.scope is not None:
    la.scope.stop_timers()
print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
