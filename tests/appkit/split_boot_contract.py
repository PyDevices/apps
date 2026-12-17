# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app a restart starts waits for the TV: Split at boot, before the receiver is found.

A board that restarts into an app comes back before its Wi-Fi does, so the
receiver chosen under Cast to isn't found yet. A real Launcher and Shell
boot into the Split app in ``sample_screen`` with the second screen in
Split and its receiver not yet listed: the app must wait, then open on the
TV with the board's screen as its trackpad once the receiver turns up. A
receiver that never turns up lets it open on the board after the wait.

    python tests/appkit/split_boot_contract.py
    micropython tests/appkit/split_boot_contract.py

``SPLIT_BOOT_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks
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
    print("can't run the Split boot checks:", e)
    sys.exit(2)

import multimer

import _headless

PLANT = os.getenv("SPLIT_BOOT_PLANT")
failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 480, 320
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/split-boot-data"


# -- the board: castio and a stand-in castdisplay ------------------------------


class _Board:
    pass


sys.modules["board_config"] = _Board()
sys.modules["castio"] = _Board()  # only an ESP32-P4 has it: here it's there


class Sink:
    def __init__(self, caps, size):
        self.caps = caps
        self._buf = bytearray(size[0] * size[1] * 2)

    def show(self):
        pass

    def stats(self):
        return {}

    def close(self):
        pass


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
    """The Roku on the network: listed once Wi-Fi is up and it's found."""

    def __init__(self):
        endpointkit.Provider.__init__(self, "cast.target", "tvs")
        self.found = False

    def scan(self):
        if not self.found:
            return []
        return [self.endpoint("den", "Roku: Den", caps={"host": "192.0.2.7", "type": "roku"})]


class Browser(endpointkit.Provider):
    """A page mirroring the board: a ``cast.target`` the second screen doesn't send to."""

    def __init__(self):
        endpointkit.Provider.__init__(self, "cast.target", "web")

    def scan(self):
        return [self.endpoint("page", "A browser", caps={"type": "browser"})]


_headless.display(SW, SH)
board = lv.display_get_default()
finger = _headless.pointer()
group = lv.group_create()
group.set_default()

from appdev import App  # noqa: E402
from applibs.app import connections, data, services  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app import secondscreen as SS  # noqa: E402
from applibs.app import shell as SH_  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402

connections.register = lambda registry=None: []
SS.SecondScreen._look = lambda self: None  # the checks list the Roku themselves: nothing searches the network
data.set_root(ROOT)
data.makedirs(ROOT)
try:
    os.remove(ROOT + "/.services.json")
except OSError:
    pass

# -- plants: each must make a check fail -------------------------------------

if PLANT == "no_wait":
    Shell.wait_for = lambda self, name, go: False
elif PLANT == "deaf":
    SS.SecondScreen.listen = lambda self, user, callback: None
elif PLANT == "waits_for_home":
    _wait_for = Shell.wait_for
    Shell.wait_for = lambda self, name, go: _wait_for(self, "split", go)
elif PLANT == "waits_for_anything":
    SS.SecondScreen.coming = property(lambda self: self.display is None and bool(endpointkit.registry.selection("cast.target")))
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)

if PLANT:
    print("PLANTED", PLANT)


def same_display(a, b):
    try:
        return SH_.same_display(a, b)
    except Exception:  # noqa: BLE001
        return False


def wait(ms=50):
    multimer.sleep_ms(ms)
    lv.tick_inc(ms)
    lv.timer_handler()


def settle(n=6):
    for _ in range(n):
        wait(20)


def texts(obj):
    """Every label's text under *obj*."""
    out = []
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        try:
            out.append(child.get_text())
        except Exception:  # noqa: BLE001 - not a label
            pass
        out.extend(texts(child))
    return out


def waiting_note():
    return [t for t in texts(lv.screen_active()) if t and t.startswith("Opening ")]


restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart

reg = endpointkit.registry
tvs = TVs()
reg.register(tvs)
reg.refresh("cast.target")
# Before the restart: the Roku was found and chosen, in Split.
tvs.found = True
reg.refresh("cast.target")
reg.select("cast.target", "tvs:den")
app = App.current() or App()
la = L.Launcher(app, {"home": "sample_screen.home", "split": "sample_screen.split"}, home="home")
la.shell = Shell(la, bar=True)  # boots the services
tv = services.enable("secondscreen")
tv.set("mode", SS.SPLIT)
settle()  # the TV draws before it goes
services.enable("secondscreen", False)
settle()

# -- the restart: the board comes back before the Roku is found ----------------

tvs.found = False
reg.refresh("cast.target")
tv = services.enable("secondscreen")
check(tv.display is None and tv.coming, "the second screen is coming: chosen, not found yet")

L._read_next = lambda clear=False: ("split", 1, None, None)  # what the restart left for this boot
name = la.boot("home")
settle()
check(name == "split", "boot names the app the restart asked for: %r" % (name,))
check(la.scope is None, "and holds it back while the TV isn't reached: %r" % (la.current,))
check(waiting_note() == ["Opening split on the TV"], "the board's screen says so: %r" % (waiting_note(),))

# Wi-Fi is up and the Roku answers.
tvs.found = True
reg.refresh("cast.target")
settle(10)
disp = tv.display
check(disp is not None and not tv.coming, "the second screen reached the Roku")
check(la.current == "split", "the app started once it was reached: %r" % (la.current,))
scope = la.scope
check(scope is not None and same_display(scope.root.get_display(), disp), "on the TV")
control = getattr(scope, "control", None)
check(control is not None and control.name == "trackpad", "with the board's screen its trackpad: %r" % (control and control.name,))
check(not waiting_note(), "and the note is gone: %r" % (waiting_note(),))
check(not restarts, "with no restart: %r" % (restarts,))

# -- a Roku that never answers: the app opens on the board after the wait -------

la.switch("home")
settle()
services.enable("secondscreen", False)
tvs.found = False
reg.refresh("cast.target")
la._close_running()
tv = services.enable("secondscreen")
SH_.TV_WAIT_MS = 300
L._read_next = lambda clear=False: ("split", 1, None, None)
la.boot("home")
settle()
check(la.scope is None and tv.coming, "it waits again while the Roku is away")
for _ in range(30):
    wait(20)
check(la.current == "split", "and starts after the wait: %r" % (la.current,))
scope = la.scope
check(scope is not None and same_display(scope.root.get_display(), board), "on the board, as there's no TV")
check(not waiting_note(), "the note is gone: %r" % (waiting_note(),))

# -- nothing to wait for: Home, or the second screen off -----------------------

la.switch("home")
settle()
la._close_running()
L._read_next = lambda clear=False: None
check(la.boot("home") == "home" and la.current == "home", "Home starts at once, TV or not: %r" % (la.current,))
la.switch("home")
settle()
services.enable("secondscreen", False)
la._close_running()
L._read_next = lambda clear=False: ("split", 1, None, None)
la.boot("home")
check(la.current == "split", "with the second screen off, the app starts at once: %r" % (la.current,))

la.switch("home")
settle()
la._close_running()
reg.register(Browser())
reg.refresh("cast.target")
reg.select("cast.target", "web:page")
tv = services.enable("secondscreen")
la.boot("home")
check(not tv.coming and la.current == "split", "a chosen page it doesn't send to isn't waited for: %r" % (la.current,))

la.switch("home")
settle()
services._reset()
print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
