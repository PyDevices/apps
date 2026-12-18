# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The second screen service on real LVGL with no window, over a stand-in castdisplay.

A real Launcher and Shell run the apps in ``sample_screen``; a stand-in for
castdisplay's ``open_mirror`` and ``open_cast`` records what it was asked
to send, and hands back a sink with a frame in memory. Each check reads the
service, the displays and what the Shell gave the app.

    python tests/appkit/secondscreen_contract.py
    micropython tests/appkit/secondscreen_contract.py

``SECONDSCREEN_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks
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
    print("can't run the second screen checks:", e)
    sys.exit(2)

import multimer

import _headless

PLANT = os.getenv("SECONDSCREEN_PLANT")
failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 480, 320
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/secondscreen-data"


# -- the board: a panel, castio, and a stand-in castdisplay ---------------------


class _Board:
    pass


class Panel:
    """The board's display driver: a frame in memory to mirror."""

    width, height = SW, SH

    def framebuffers(self):
        return (bytearray(SW * SH * 2), None, SW * SH * 2, SW * 2)


board_config = _Board()
board_config.display_drv = Panel()
sys.modules["board_config"] = board_config
sys.modules["castio"] = _Board()  # only an ESP32-P4 has it: here it's there


class _Uibc:
    drawn_on = None
    detached = 0

    def key_events(self):
        return []

    def draw_on(self, disp):
        self.drawn_on = disp

    def detach(self):
        self.detached += 1


class Sink:
    """What castdisplay sends: a frame of its own in Cast only."""

    def __init__(self, how, caps, size=None):
        self.how, self.caps = how, caps
        self._buf = bytearray(size[0] * size[1] * 2) if size else None
        if size:
            # a Miracast CastDisplay hears the laptop's mouse and keys
            self.width, self.height = size
            self.pressed = []
            self.touch_read = lambda: tuple(self.pressed)
            self.uibc = _Uibc()
        self.shown = 0
        self.closed = False

    def show(self):
        self.shown += 1

    def stats(self):
        return {"fps": 20}

    def close(self):
        self.closed = True


class Endpoints:
    SENDS = ("roku", "windows", "rtsp", "hls", "dlna")
    opened = []

    @staticmethod
    def open_mirror(caps, display, name="PyDevices", fps=25, audio=None, log=None):
        s = Sink("mirror", caps)
        s.display = display
        Endpoints.opened.append(s)
        return s

    @staticmethod
    def open_cast(caps, width=1280, height=720, name="PyDevices", fps=20, bitrate=2_000_000, audio=None, log=None):
        s = Sink("cast", caps, (width, height))
        Endpoints.opened.append(s)
        return s


class Castdisplay:
    endpoints = Endpoints


sys.modules["castdisplay"] = Castdisplay
sys.modules["castdisplay.endpoints"] = Endpoints


class TVs(endpointkit.Provider):
    def __init__(self):
        endpointkit.Provider.__init__(self, "cast.target", "tvs")

    def scan(self):
        return [
            self.endpoint("den", "Roku: Den", caps={"host": "192.0.2.7", "type": "roku"}),
            self.endpoint("browser", "Mirror to a browser", caps={"type": "browser"}),
        ]


_headless.display(SW, SH)

from appdev import App  # noqa: E402
from applibs.app import connections, data, keys, services  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app import secondscreen as SS  # noqa: E402
from applibs.app import shell as SH_  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from sample_screen import seen  # noqa: E402

connections.register = lambda registry=None: []
data.set_root(ROOT)
data.makedirs(ROOT)
try:
    os.remove(ROOT + "/.services.json")
except OSError:
    pass

# -- plants: each must make a check fail -------------------------------------

if PLANT == "board_not_back":
    Shell.built = lambda self, scope: None
elif PLANT == "everything_on_tv":
    Shell.second_screen = lambda self, scope: services.get("secondscreen") if scope.name != self.launcher.home and services.get("secondscreen") and services.get("secondscreen").display else None
elif PLANT == "delete_under_app":
    SS.SecondScreen._app_on = lambda self, disp: False
elif PLANT == "parked_at_home":
    SS.SecondScreen._app_on = lambda self, disp: True
elif PLANT == "keyboard_on_default":
    SH_.layer_top = lambda: lv.layer_top()
elif PLANT == "still_not_resent":
    SS.SecondScreen._tick = lambda self, _t=None: None
elif PLANT == "home_on_tv":
    _make_home = Shell.make_home_button

    def _on_tv(self):
        tv = services.get("secondscreen")
        if tv is not None and tv.display is not None:
            tv.display.set_default()
        return _make_home(self)

    Shell.make_home_button = _on_tv
elif PLANT == "home_not_told":
    SS.SecondScreen.changed = lambda self, key, value: (self._close(), self._follow()) if key == "mode" else None
elif PLANT == "no_cast_input":
    SS._bind_input = lambda disp, sink: ()
elif PLANT == "browser_target":
    SS.SecondScreen.sends_to = staticmethod(lambda ep: True)
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)

if PLANT:
    print("PLANTED", PLANT)


def same(a, b):
    """Whether *a* and *b* are one LVGL object. A display is told by its
    width: LVGL hands back a new wrapper for one each time."""
    try:
        if hasattr(a, "get_horizontal_resolution") and hasattr(b, "get_horizontal_resolution"):
            return a.get_horizontal_resolution() == b.get_horizontal_resolution()
        return a is b or a == b
    except Exception:  # noqa: BLE001
        return a is b


def finish():
    # The services' timers would keep the program running.
    services.enable("secondscreen", False)
    services._reset()
    print("%d checks, %d failed" % (checks[0], len(failures)))
    sys.exit(1 if failures else 0)


def wait(ms=50):
    multimer.sleep_ms(ms)
    lv.tick_inc(ms)
    lv.timer_handler()


# -- the device ------------------------------------------------------------------

# An app that doesn't close cleanly would restart the program: here that's
# recorded and refused, so the run carries on and a check says so.
restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart
reg = endpointkit.registry
tvs = reg.register(TVs())
reg.refresh("cast.target")
la = L.Launcher(App.current() or App(), {"home": "sample_screen.home", "tv": "sample_screen.tv",
                                         "board": "sample_screen.board"}, home="home")
la.info["board"] = {"second_screen": False}
shell = Shell(la)
la.shell = shell
board = lv.display_get_default()
check(same(SH_.board_display(), board), "the Shell knows the board's display")
check("secondscreen" in services.known(), "a board with castio can run the second screen")
la.switch("home")

# Off until it's turned on; then it waits for a receiver.
check(services.get("secondscreen") is None, "the second screen is off until it's turned on")
tv = services.enable("secondscreen")
heard = []
tv.listen("checks", lambda event, value: heard.append((event, value)))
check(tv is not None and tv.target is None and tv.mode == SS.MIRROR, "on, in Mirror, sending to nothing")
check(tv.status == "Choose a receiver under Cast to", "and it says what to do: %r" % (tv.status,))

# Mirror: the panel goes to the chosen receiver.
reg.select("cast.target", "tvs:browser")
check(tv.target is None, "Mirror to a browser runs itself: the second screen leaves it")
reg.select("cast.target", "tvs:den")
sink = Endpoints.opened[-1] if Endpoints.opened else None
check(tv.target is not None and tv.target.id == "tvs:den", "it sends to the Roku chosen under Cast to")
check(sink is not None and sink.how == "mirror" and sink.display is board_config.display_drv,
      "in Mirror it sends the board's panel: %r" % (sink and sink.how,))
check(tv.display is None, "Mirror makes no display of its own")
check(("target", tv.target) in heard, "listeners hear the target")
la.switch("tv")
check(same(seen["tv"].root.get_display(), board), "in Mirror an app stays on the board")
check(sink.closed is False and tv.target is not None, "switching apps leaves the mirror running")
la.switch("home")

def _indevs():
    # LVGL lists the newest first: a probe made now is ahead of all of them
    probe = lv.indev_create()
    out = []
    i = probe.get_next()
    while i is not None:
        out.append(i)
        i = i.get_next()
    probe.delete()
    return out


board_indevs = _indevs()

# Cast only: a 1280 x 720 display of its own, with the TV's home on it.
tv.set("mode", SS.CAST)
cast = Endpoints.opened[-1]
check(sink.closed, "a new mode closes the old stream")
check(cast is not sink and cast.how == "cast", "and Cast only opens a cast: %r" % (cast.how,))
if sys.implementation.name == "micropython":
    # The stream's frame is the service's to hold, not the next app's leak.
    frame = SS.WIDTH * SS.HEIGHT * 2
    check(tv.held >= frame, "the stream's %d B frame counts as held: %r" % (frame, tv.held))
    check(services.held() == tv.held, "and services.held() says so: %r" % (services.held(),))
disp = tv.display
check(disp is not None and disp.get_horizontal_resolution() == SS.WIDTH and disp.get_vertical_resolution() == SS.HEIGHT,
      "Cast only lays out on a 1280 x 720 display")
check(same(lv.display_get_default(), board), "the board's display stays the default")
check(disp is not None and disp.get_screen_active() == tv.home, "the TV shows its own home while the board is Home")
mine = [i for i in _indevs() if same(i.get_display(), disp)]
check(sorted(i.get_type() for i in mine) == sorted([lv.INDEV_TYPE.POINTER, lv.INDEV_TYPE.KEYPAD]),
      "the cast's display has a pointer and a keypad of its own: %r" % ([i.get_type() for i in mine],))
check(not [i for i in _indevs() if same(i.get_display(), board) and i not in board_indevs] and len(_indevs()) == len(board_indevs) + 2,
      "and the board's own inputs are untouched")
check(same(tv.sink.uibc.drawn_on, disp), "the laptop's cursor is drawn on the cast's display")
shown = cast.shown
tv._tick()
check(cast.shown > shown, "a still picture goes out again each second, for a receiver that joins late")

# What the TV shows while the board is Home is chosen in Settings: the
# clock, the Camera app's photos or About, and the camera where there's one.
home_choice = [c for c in tv.choices if c[0] == "home"]
offered = [v for v, _ in home_choice[0][2]] if home_choice else []
check(offered == [SS.CLOCK, SS.PHOTOS, SS.ABOUT], "Settings offers the clock, photos and About, and no camera here: %r" % (offered,))
check(tv.home_page == SS.CLOCK, "the clock until another is chosen: %r" % (tv.home_page,))
tv.set("home", SS.ABOUT)
check(tv.home_page == SS.ABOUT and ("home", SS.ABOUT) in heard, "a new choice is told to Home: %r" % ([h for h in heard if h[0] == "home"],))
check(Endpoints.opened[-1] is cast and not cast.closed, "and the cast carries on")
tv.set("home", SS.CLOCK)

# An app opens on the TV, and its card on the board. Its keyboard is made
# afresh while the TV is the default display.
seen.clear()
keys._kb["board"] = None
shell.home_button = None  # as with a bar: made the first time an app has no Home on it
la.switch("tv")
wait()
scope = seen.get("tv")
check(scope is not None and same(seen.get("tv_default"), disp), "the TV's display is the default while the app builds")
if not same(lv.display_get_default(), board):
    check(False, "and the board's is the default again once it has built")
    print("the rest can't run on the wrong display")
    finish()
checks[0] += 1
check(scope is not None and scope.size == (SS.WIDTH, SS.HEIGHT), "the app gets the TV's size: %r" % (scope and scope.size,))
check(disp.get_screen_active() != tv.home, "the app's screen is on the TV")
home = shell.home_button
check(home is not None and same(home.get_display(), board) and not home.has_flag(lv.obj.FLAG.HIDDEN),
      "Home is on the board's screen while the app is on the TV")
kb = seen.get("keyboard")
check(kb is not None and same(kb.get_parent(), board.get_layer_top()), "the keyboard is on the board's screen")
texts = []


def _walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if hasattr(c, "get_text"):
            texts.append(c.get_text())
        _walk(c)


_walk(board.get_screen_active())
check(any("Stop" in t for t in texts), "the board shows the card with Stop: %r" % (texts,))
check(any("Den" in t for t in texts), "and what's casting where: %r" % (texts,))

# An app that stays on the board.
seen.clear()
la.switch("board")
wait()
check(seen.get("board") is not None and disp.get_screen_active() == tv.home,
      "an app with \"second_screen\": false stays on the board, and the TV shows its home")

# Stopping under an app: its screens stay until it has gone, then Home.
seen.clear()
la.switch("tv")
wait()
reg.select("cast.target", None)
check(tv.target is None and cast.closed, "choosing nothing stops the cast")
check(len(_indevs()) == len(board_indevs), "and the cast's pointer and keypad go with it: %d, was %d" % (len(_indevs()), len(board_indevs)))
check(("target", None) in heard, "and listeners hear it")
for _ in range(20):
    wait(20)
check(la.current == "home", "the app on the TV goes, and Home comes back: %r" % (la.current,))
check(tv.display is None and tv._left is None, "the TV's display goes once the app has: %r" % (tv._left,))

# Stop on the card: Home first, then the cast stops.
reg.select("cast.target", "tvs:den")
la.switch("tv")
wait()
check(tv.target is not None and tv.display is not None, "casting again in Cast only")
shell.cast_card(seen["tv"], tv, lv.obj(board.get_screen_active()))
_stop = tv.stop_casting


def _stopping():
    heard.append(("stopped", la.current))
    _stop()


tv.stop_casting = _stopping
# Press Stop on the card just made.
card_stop = []


def _find_stop(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if hasattr(c, "get_text") and "Stop" in c.get_text():
            card_stop.append(c.get_parent())
        _find_stop(c)


_find_stop(board.get_screen_active())
if card_stop:
    card_stop[-1].send_event(lv.EVENT.CLICKED, None)
for _ in range(30):
    wait(20)
check(("stopped", "home") in heard, "Stop goes Home before the cast stops: %r" % ([h for h in heard if h[0] == "stopped"],))
check(tv.target is None and tv.display is None, "and then nothing is sent")
check(tv.held == 0 and services.held() == 0, "and nothing is held for it: %r" % (tv.held,))
# With Home on the TV no app is waiting for its display: a parked one would
# keep the stream's frame, megabytes, for good.
check(tv._left is None, "and the TV's display goes with it, not left for an app: %r" % (tv._left,))

check(not restarts, "every app closed cleanly: %r" % (restarts,))
# Turned off while casting from Home.
reg.select("cast.target", "tvs:den")
last = Endpoints.opened[-1]
check(tv.display is not None and not last.closed, "casting again from Home")
services.enable("secondscreen", False)
check(services.get("secondscreen") is None, "turning it off stops it")
check(last.closed and tv.display is None and tv._left is None,
      "and closes the stream and its display: %r" % (tv._left,))
finish()
