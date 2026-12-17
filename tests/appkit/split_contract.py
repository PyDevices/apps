# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split on real LVGL with no window: the app on the TV, the board's screen its trackpad.

A real Launcher and Shell run the apps in ``sample_screen`` with the second
screen in Split, over the stand-in castdisplay `secondscreen_contract.py`
uses, and then on a wired display. A pointer on the board's screen drags,
taps and scrolls on the trackpad, and types on the keyboard; each check
reads what happened on the TV.

    python tests/appkit/split_contract.py
    micropython tests/appkit/split_contract.py

``SPLIT_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks must
then fail. Exits 1 if a check fails, 2 if something it needs isn't there.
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
if sys.implementation.name != "micropython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))  # ttfio over freetype-py
sys.path[:0] = _PATHS

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the Split checks:", e)
    sys.exit(2)

import multimer

import _headless

PLANT = os.getenv("SPLIT_PLANT")
failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 480, 320
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/split-data"


# -- the board: castio, a stand-in castdisplay, and a wired display ------------


class _Board:
    pass


board_config = _Board()
board_config.second_display = _Board()  # a panel wired beside the board's own
sys.modules["board_config"] = board_config
sys.modules["castio"] = _Board()  # only an ESP32-P4 has it: here it's there


class Sink:
    def __init__(self, caps, size):
        self.caps = caps
        self._buf = bytearray(size[0] * size[1] * 2)
        self.closed = False

    def show(self):
        pass

    def stats(self):
        return {}

    def close(self):
        self.closed = True


class Endpoints:
    SENDS = ("roku", "windows", "rtsp", "hls", "dlna")

    @staticmethod
    def open_cast(caps, width=1280, height=720, name="PyDevices", fps=20, bitrate=2_000_000, audio=None, log=None):
        return Sink(caps, (width, height))


class Castdisplay:
    endpoints = Endpoints


sys.modules["castdisplay"] = Castdisplay
sys.modules["castdisplay.endpoints"] = Endpoints


class TVs(endpointkit.Provider):
    def __init__(self):
        endpointkit.Provider.__init__(self, "cast.target", "tvs")

    def scan(self):
        return [self.endpoint("den", "Roku: Den", caps={"host": "192.0.2.7", "type": "roku"})]


_headless.display(SW, SH)
board = lv.display_get_default()
finger = _headless.pointer()  # the board's touch panel
group = lv.group_create()
group.set_default()

from appdev import App  # noqa: E402
from applibs.app import connections, data, keys, services
from applibs.ui import split  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app import secondscreen as SS  # noqa: E402
from applibs.app import shell as SH_  # noqa: E402
from applibs.ui import trackpad as TP  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from sample_screen import seen  # noqa: E402

# The wired panel, drawn with no window.
_wired_lv = []


def _wired_display(local_id):
    if not _wired_lv:
        disp = lv.display_create(SS.WIDTH, SS.HEIGHT)
        disp.set_color_format(lv.COLOR_FORMAT.RGB565)
        buf = bytearray(SS.WIDTH * SS.HEIGHT * 2)
        disp.set_buffers(buf, None, len(buf), lv.DISPLAY_RENDER_MODE.DIRECT)
        disp.set_flush_cb(lambda d, a, p: d.flush_ready())
        board.set_default()
        _wired_lv.append({"disp": disp, "home": None, "idle": None, "clock": None, "date": None, "buf": buf})
    return _wired_lv[0]


SS._wired_display = _wired_display
connections.register = lambda registry=None: []
data.set_root(ROOT)
data.makedirs(ROOT)
try:
    os.remove(ROOT + "/.services.json")
except OSError:
    pass

# -- plants: each must make a check fail -------------------------------------

if PLANT == "keyboard_at_bottom":
    keys.room = lambda obj: None
elif PLANT == "pointer_on_board":
    _make_pointer = TP.Trackpad._make_pointer
    TP.Trackpad._make_pointer = lambda self, disp: _make_pointer(self, board)
elif PLANT == "tap_no_click":
    TP.Trackpad.click = lambda self: None
elif PLANT == "two_fingers_move":
    TP.fingers = lambda devices: 1
elif PLANT == "control_left_open":
    split.Control.close = lambda self: None
elif PLANT == "split_is_cast":
    SS.SecondScreen.mode = property(lambda self: SS.CAST if self.settings.get("mode") in (SS.CAST, SS.SPLIT) else SS.MIRROR)
elif PLANT == "enter_keeps_keyboard":
    keys.hide = lambda: None
elif PLANT == "wired_deleted":
    SS.SecondScreen._idle = staticmethod(lambda wired: wired["disp"].delete())
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)

if PLANT:
    print("PLANTED", PLANT)


def same_display(a, b):
    try:
        return SH_.same_display(a, b)
    except Exception:  # noqa: BLE001 - a display deleted under a plant
        return False


def finish():
    services.enable("secondscreen", False)
    services._reset()
    print("%d checks, %d failed" % (checks[0], len(failures)))
    sys.exit(1 if failures else 0)


def wait(ms=50):
    multimer.sleep_ms(ms)
    lv.tick_inc(ms)
    lv.timer_handler()


def settle(n=6):
    for _ in range(n):
        wait(20)


def coords(obj):
    a = lv.area_t()
    obj.get_coords(a)
    return (a.x1, a.y1, a.x2, a.y2)


#: Long enough between two touches for LVGL to read the panel each time.
READ = 40


def drag(x, y, steps, dx, dy):
    """Press at (*x*, *y*) on the board's screen, move *steps* times by
    (*dx*, *dy*), and lift."""
    _headless.touch(x, y, True, READ)
    for _ in range(steps):
        x += dx
        y += dy
        _headless.touch(x, y, True, READ)
    _headless.touch(x, y, False, READ)
    settle()


def tap(x, y):
    _headless.touch(x, y, True, READ)
    _headless.touch(x, y, False, READ)
    settle()


restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart
reg = endpointkit.registry
reg.register(TVs())
reg.refresh("cast.target")
la = L.Launcher(App.current() or App(), {"home": "sample_screen.home", "split": "sample_screen.split"}, home="home")
shell = Shell(la, bar=True)  # the room starts below the bar
la.shell = shell
la.switch("home")

tv = services.enable("secondscreen")
tv.set("mode", SS.SPLIT)
reg.select("cast.target", "tvs:den")
disp = tv.display
check(tv.mode == SS.SPLIT and disp is not None, "Split opens the TV's display, as Cast only does")
check(any(ep.id == "wired:panel" for ep in reg.endpoints("cast.target")), "a wired display is offered under Cast to")

# -- the app goes on the TV, and the board's screen becomes its trackpad -----
seen.clear()
la.switch("split")
settle()
scope = seen.get("split")
if scope is None or disp is None:
    check(False, "the app opened")
    finish()
check(same_display(scope.root.get_display(), disp), "the app is on the TV")
check(same_display(lv.display_get_default(), board), "the board's display is the default once it has built")
control = scope.control
check(control is not None and control.name == "trackpad", "scope.control is the trackpad: %r" % (control and control.name,))
if control is None:
    finish()
pad = control.surface
check(same_display(pad.pad.get_display(), board), "the trackpad is on the board's screen")
check(same_display(pad.pointer.get_display(), disp), "its pointer is on the TV")
check(pad.cursor.get_parent() == disp.get_layer_sys(), "and so is the pointer you see")
px, py = coords(pad.pad)[0] + 100, coords(pad.pad)[1] + 100

# A tap clicks what the pointer is over: it starts in the middle, on the button.
start = (pad.x, pad.y)
tap(px, py)
check(seen["clicks"] == 1, "a tap clicks the button under the pointer: %d clicks" % seen["clicks"])
check((pad.x, pad.y) == start, "and doesn't move the pointer")

# A drag moves the pointer, further on the TV than on the board.
drag(px, py, 10, 3, 0)
check(pad.x - start[0] > 30 * 2, "a drag of 30 moves the pointer further on the TV: %d" % (pad.x - start[0]))
check(seen["clicks"] == 1, "a drag doesn't click")

# Far up and left, the pointer stops in the corner, on the text field.
for _ in range(4):
    drag(px + 150, py + 150, 10, -15, -15)
check((pad.x, pad.y) == (0, 0), "the pointer stops at the TV's edge: %r" % ((pad.x, pad.y),))

# A tap on the field brings the keyboard over the board's whole screen.
field = seen["field"]
tap(px, py)
kb = keys.keyboard()
check(keys.is_shown(), "tapping the TV's text field opens the keyboard")
check(same_display(kb.get_display(), board), "on the board's screen")
check(coords(kb) == coords(control.room), "over the trackpad's room: %r vs %r" % (coords(kb), coords(control.room)))

# Typing on it types into the field on the TV: q is the second key on the first row.
kx1, ky1, kx2, ky2 = coords(kb)
kw, kh = kx2 - kx1 + 1, ky2 - ky1 + 1
tap(kx1 + kw * 7 // 52, ky1 + kh // 8)
check(field.get_text() == "q", "a key typed into the field on the TV: %r" % (field.get_text(),))
# OK, at the end of the last row, gives the screen back.
tap(kx2 - 8, ky2 - 8)
check(not keys.is_shown(), "Enter gives the board's screen back to the trackpad")
check(field.get_text() == "q", "and the field keeps its text")

# The keyboard goes too when the app moves the focus off the field.
tap(px, py)
check(keys.is_shown(), "the keyboard opens again")
lv.group_focus_obj(seen["button"])
settle()
check(not keys.is_shown(), "and goes when the focus leaves the field")

# Two fingers scroll what's under the pointer: the list in the bottom-right corner.
for _ in range(4):
    drag(px, py, 10, 15, 15)
box = seen["box"]
check(box.get_scroll_y() == 0, "the list starts at the top")


class TwoFingers:
    points = ((10, 10), (60, 10))


pad._devices = [TwoFingers()]
drag(px, py + 100, 10, 0, -5)
pad._devices = []
check(box.get_scroll_y() > 0, "two fingers dragged up scroll the list under the pointer: %d" % box.get_scroll_y())
check(pad.x >= 1270 and pad.y >= 710, "and leave the pointer where it was: %r" % ((pad.x, pad.y),))
# One finger on the strip down the right edge scrolls too.
was = box.get_scroll_y()
sx = coords(pad.strip)[0] + 10
drag(sx, py + 100, 10, 0, -5)
check(box.get_scroll_y() > was, "a finger on the right edge scrolls: %d -> %d" % (was, box.get_scroll_y()))

# The app switches surface while it runs.


class Blank:
    def __init__(self, control):
        self.closed = False
        lv.label(control.room).set_text("blank")

    def close(self):
        self.closed = True


class Surfaces:
    Blank = Blank


sys.modules["split_surfaces"] = Surfaces
split.register("blank", "split_surfaces", "Blank")
pointer = pad.pointer
blank = control.show("blank")
check(control.name == "blank" and isinstance(blank, Blank), "scope.control.show switches surface")
check(pad.pointer is None, "and closes the trackpad, pointer and all")
try:
    control.show("nothing")
    check(False, "an unknown surface is refused")
except ValueError:
    checks[0] += 1
pad = control.show("trackpad")
check(control.name == "trackpad" and pad.pointer is not None, "and back to the trackpad")

# Home: the controller closes with the app, and the keyboard goes back to the bottom.
la.switch("home")
settle()
check(pad.pointer is None and keys._kb["room"] is None, "going Home closes the controller")
check(disp.get_screen_active() == tv.home, "and the TV shows its home")
check(disp.get_layer_sys().get_child_count() == 0, "with no pointer left on it: %d" % disp.get_layer_sys().get_child_count())

# -- a wired display: no stream, the same Split -----------------------------
reg.select("cast.target", "wired:panel")
wired = tv.display
check(tv.target is not None and tv.target.id == "wired:panel" and wired is not None, "Split on the wired display: %r" % (tv.status,))
seen.clear()
la.switch("split")
settle()
scope = seen.get("split")
check(scope is not None and same_display(scope.root.get_display(), wired), "the app opens on the wired display")
check(scope is not None and scope.control is not None and same_display(scope.control.surface.pointer.get_display(), wired),
      "with the trackpad's pointer on it")
la.switch("home")
settle()
tv.set("mode", SS.MIRROR)
check(tv.target is None and "Mirror" in tv.status, "Mirror on a wired display says why it can't: %r" % (tv.status,))
reg.select("cast.target", None)
w = _wired_lv[0]
try:
    ok = w["disp"].get_screen_active() == w["idle"]
except Exception:  # noqa: BLE001
    ok = False
check(ok, "a wired display stays when it's let go, dark")

check(not restarts, "every app closed cleanly: %r" % (restarts,))
finish()
