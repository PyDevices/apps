# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split's surfaces on real LVGL with no window: the gamepad, the MIDI surface and an app's own.

A real Launcher and Shell open apps on the TV in Split, as
`split_contract.py` does, each asking for its surface in its ``app.json``.
A pointer on the board's screen presses the surface, and each check reads
what reached the app on the TV: keys from the gamepad (Snake steers by
them), notes from the MIDI surface through MIDI in, and an app's own
surface drawn after its ``main``.

    python tests/appkit/split_surfaces_contract.py
    micropython tests/appkit/split_surfaces_contract.py

``SURFACES_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks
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
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS, _ROOT, _join(_OMNI, "packages", "endpointkit"),
          _join(_OMNI, "packages", "midiports"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))  # ttfio over freetype-py
sys.path[:0] = _PATHS

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
    from midiports import endpoints as midi_endpoints
except ImportError as e:
    print("can't run the Split surface checks:", e)
    sys.exit(2)

if not hasattr(midi_endpoints, "add_backend"):
    print("can't run the Split surface checks: this midiports has no add_backend")
    sys.exit(2)

import multimer

import _headless

PLANT = os.getenv("SURFACES_PLANT")
PLANTS = ("keys_reach_surface", "pad_types_nothing", "split_key_ignored", "midi_not_chosen", "midi_choice_kept",
          "midi_follow_ignored", "own_before_main", "own_left_open", "tv_stays_default")
failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 800, 480
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/split-surfaces-data"


# -- the board: castio, a stand-in castdisplay -----------------------------------


class _Board:
    pass


sys.modules["board_config"] = _Board()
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

import inputevents as events  # noqa: E402
from appdev import App, HostEvents  # noqa: E402
from applibs.app import connections, data, keys, services
from applibs.media import screenmidi
from applibs.ui import split  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app import secondscreen as SS  # noqa: E402
from applibs.app import shell as SH_  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from sample_screen import seen  # noqa: E402

from apps.gamepad import split as pad_split  # noqa: E402
from apps.gamepad.pad import A  # noqa: E402

connections.register = lambda registry=None: []
data.set_root(ROOT)
data.makedirs(ROOT)
for name in (".services.json", "endpoints.json"):
    try:
        os.remove(ROOT + "/" + name)
    except OSError:
        pass

# -- plants: each must make a check fail -------------------------------------

if PLANT == "keys_reach_surface":
    split.Control.apart = lambda self, build: build()
elif PLANT == "pad_types_nothing":
    pad_split.Gamepad._type = lambda self, name: None
elif PLANT == "split_key_ignored":
    _control = Shell.control

    def _no_key(self, scope, tv, room):
        info = self.launcher.info.pop(scope.name, None)
        try:
            return _control(self, scope, tv, room)
        finally:
            if info is not None:
                self.launcher.info[scope.name] = info

    Shell.control = _no_key
elif PLANT == "midi_not_chosen":
    _select = endpointkit.Registry.select

    def _skip_screen(self, kind, ids, confirm=False):
        if kind == "midi.in" and screenmidi.ID in (ids or ()):
            return None
        return _select(self, kind, ids, confirm)

    endpointkit.Registry.select = _skip_screen
elif PLANT == "midi_choice_kept":
    screenmidi.close = lambda: None
elif PLANT == "midi_follow_ignored":
    split.Control.follows_midi = lambda self: None
elif PLANT == "own_before_main":
    _init = split.Control.__init__

    def _now(self, scope, room, display, where="", name=None, later=False):
        _init(self, scope, room, display, where, name, False)

    split.Control.__init__ = _now
elif PLANT == "own_left_open":
    split.Own.close = lambda self: None
elif PLANT == "tv_stays_default":
    _built = Shell.built

    def _tv_kept(self, scope):
        tv_now = lv.display_get_default()
        _built(self, scope)
        tv_now.set_default()

    Shell.built = _tv_kept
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
    # Nothing left to run: the window's polling and the apps' timers would
    # keep the program going after the last line.
    multimer.stop_all()
    multimer.keepalive(False)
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


def press(x, y, hold=READ):
    _headless.touch(x, y, True, READ)
    _headless.touch(x, y, True, hold)
    _headless.touch(x, y, False, READ)
    settle()


def press_on(obj, fx=0.5, fy=0.5):
    """Press *obj* at a share of its width and height across and down."""
    x1, y1, x2, y2 = coords(obj)
    press(x1 + int((x2 - x1) * fx), y1 + int((y2 - y1) * fy))


# A computer's window reports the mouse itself, and MultiTouch follows it
# there rather than LVGL's one pointer: the gamepad's buttons are found by
# where the mouse is on the board's screen, though the TV's is the default.
_mouse = []


def _read_mouse():
    got = _mouse[:]
    del _mouse[:]
    return got


window = HostEvents(_read_mouse)


def click_on(obj, fx=0.5, fy=0.5):
    """Click *obj* with the window's mouse, at a share of its width and height."""
    x1, y1, x2, y2 = coords(obj)
    at = (x1 + int((x2 - x1) * fx), y1 + int((y2 - y1) * fy))
    _mouse.append(events.Button(events.MOUSEBUTTONDOWN, at, 1, False, 0))
    settle(2)
    _mouse.append(events.Button(events.MOUSEBUTTONUP, at, 1, False, 0))
    settle()


def opened(name):
    seen.clear()
    la.switch(name)
    settle()
    scope = seen.get(name)
    check(scope is not None, "%s opened" % name)
    return scope


restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


def _hand_over_snake():
    """Have Snake hand its game to the checks. Nothing here keeps its module
    or its main, or the launcher would call it a leak."""
    import apps.snake as app

    real = app.main

    def main(scope):
        seen["snake"] = scope
        seen["game"] = real(scope)

    app.main = main


_hand_over_snake()

L.restart_into = _no_restart
reg = endpointkit.registry
reg.set_store(ROOT + "/endpoints.json")
if PLANT == "midi_not_chosen" and hasattr(reg, "set_auto"):
    reg.set_auto("midi.in", False)
reg.register(TVs())
reg.refresh("cast.target")
APPS = {
    "home": "sample_screen.home",
    "keyed": "sample_screen.keyed",
    "drawn": "sample_screen.drawn",
    "undrawn": "sample_screen.undrawn",
    "listener": "sample_screen.listener",
    "snake": "apps.snake",
    "gamepad": "apps.gamepad",
    "midicontroller": "apps.midicontroller",
}
la = L.Launcher(App.current() or App(), APPS, home="home")
la.info.update({
    "keyed": {"split": "gamepad"},
    "snake": {"title": "Snake", "split": "gamepad"},
    "drawn": {"split": "own"},
    "undrawn": {"split": "own"},
    "listener": {"title": "Listener"},
})
shell = Shell(la, bar=True)
la.shell = shell
la.switch("home")

tv = services.enable("secondscreen")
tv.set("mode", SS.SPLIT)
reg.select("cast.target", "tvs:den")
disp = tv.display
check(tv.mode == SS.SPLIT and disp is not None, "Split opens the TV's display")
if disp is None:
    finish()

# -- the gamepad: its d-pad and buttons are keys on the TV --------------------
scope = opened("keyed")
control = scope.control if scope is not None else None
check(control is not None and control.name == "gamepad", "app.json's split picks the gamepad: %r" % (control and control.name,))
if control is None or control.name != "gamepad":
    finish()
pad = control.surface
check(same_display(pad.st["dpad"].get_display(), board), "the gamepad is on the board's screen")
group = lv.group_get_default()
check(group.get_obj_count() == seen["group_size"],
      "its controls stay out of the app's focus group: %d, was %d" % (group.get_obj_count(), seen["group_size"]))
press_on(pad.st["buttons"][A])
check(seen["presses"] == 1, "A presses what has the focus on the TV: %d presses" % seen["presses"])
press_on(pad.st["dpad"], 0.9, 0.5)
check(lv.KEY.RIGHT in seen["keys"], "the d-pad's right is the Right key on the TV: %r" % (seen["keys"],))
press_on(pad.st["dpad"], 0.5, 0.1)
check(seen["keys"][-1:] == [lv.KEY.UP], "and its top is Up: %r" % (seen["keys"],))
check(lv.group_get_default().get_focused() == seen["field"], "the app's field keeps the focus")

# -- Snake on the TV, steered from the board's screen with a mouse --------------
la.app.register(window)
scope = opened("snake")
game = seen.get("game")
control = scope.control if scope is not None else None
check(control is not None and control.name == "gamepad", "Snake's app.json gives it the gamepad")
if game is None or control is None or control.name != "gamepad":
    finish()
pad = control.surface
check(game.timer is None, "Snake waits for a start")
click_on(pad.st["buttons"][A])
check(game.timer is not None, "A, clicked with a computer's mouse, starts it")
click_on(pad.st["dpad"], 0.5, 0.1)
for _ in range(10):
    wait(50)
check(game.game.heading == (0, -1), "the d-pad's top turns the snake up: %r" % (game.game.heading,))
check(same_display(game.field.get_display(), disp), "and the snake is on the TV")
game = None  # the launcher checks nothing keeps the app once it's closed
la.app.unregister(window)

# -- the MIDI surface: an app that follows MIDI in, and hears the pads ----------
scope = opened("listener")
control = scope.control if scope is not None else None
check(control is not None and control.name == "midi",
      "an app that follows MIDI in, with no split key, gets the MIDI surface: %r" % (control and control.name,))
if control is None or control.name != "midi":
    finish()
midi = control.surface
check(screenmidi.ID in [ep.id for ep in reg.endpoints("midi.in")], "\"This board's screen\" is listed under MIDI in")
check(screenmidi.ID in reg.chosen("midi.in"), "and chosen beside the other inputs")
check(seen.get("inputs") == [screenmidi.ID], "the app heard its choice move: %r" % (seen.get("inputs"),))
check("setup" not in midi.tabs and "pads" in midi.tabs, "it has MIDI Controller's tabs but Setup: %r" % (sorted(midi.tabs),))
check(same_display(midi.grid.pad(0).get_display(), board), "the pads are on the board's screen")
press_on(midi.grid.pad(12))  # the bottom-left pad: note 36
heard = bytes(seen["heard"])
check(b"\x90\x24" in heard, "a pad plays its note into the app's MIDI in: %r" % (heard,))
check(b"\x80\x24" in heard or b"\x90\x24\x00" in heard, "and lets it go: %r" % (heard,))
saved = ""
try:
    with open(ROOT + "/endpoints.json") as f:
        saved = f.read()
except OSError:
    pass
check(screenmidi.ID not in saved, "the choice of the board's screen is never saved: %r" % (saved,))

opened("home")
check(screenmidi.ID not in [ep.id for ep in reg.endpoints("midi.in")], "going Home takes it off MIDI in")
check(screenmidi.ID not in reg.chosen("midi.in"), "and out of the choice: %r" % (reg.chosen("midi.in"),))

# -- an app's own surface, drawn once its main has run ------------------------
scope = opened("drawn")
control = scope.control if scope is not None else None
check(control is not None and control.name == "own", "\"split\": \"own\" draws the app's own surface")
check(seen.get("order") == ["main", "split"], "after its main: %r" % (seen.get("order"),))
mine = seen.get("mine")
check(mine is not None and same_display(mine["button"].get_display(), board), "on the board's screen")
check(mine is not None and mine["button"].get_group() != lv.group_get_default(), "with its buttons out of the app's focus group")
opened("home")
check(mine is not None and mine["closed"], "and closed with the app")

scope = opened("undrawn")
control = scope.control if scope is not None else None
check(control is not None and control.name == "trackpad", "an app with no split() to draw gets the trackpad")
opened("home")

try:
    split.surface_class("gamepad", None)
    check(False, "a surface whose app isn't there is refused")
except ValueError:
    checks[0] += 1

check(not restarts, "every app closed cleanly: %r" % (restarts,))
finish()
