# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open Clock from Home, change faces, then read the choice in a new process."""

import os
import sys
import time

_HERE = __file__.rsplit("/", 1)[0]
_ROOT = _HERE + "/../.."
sys.path[:0] = [_ROOT + "/lib", _ROOT, _HERE + "/.."]

try:
    import lvgl as lv
    from appdev import App
except ImportError as exc:
    print("can't run the Clock app checks:", exc)
    sys.exit(2)

import _headless
import multimer
from applibs.app import Launcher, connections, data, keys
from applibs.app.shell import Shell
from applibs.time import alarms, forecast, localtime

W, H = (int(n) for n in os.getenv("CLOCK_SIZE", "800x480").split("x"))
MODE = os.getenv("CLOCK_APP_MODE")
SHOTS = os.getenv("CLOCK_SHOTS")

_headless.display(W, H)
_headless.pointer()
group = lv.group_create()
group.set_default()

connections.register = lambda registry=None: []
localtime.now = lambda: (2026, 12, 9, 21, 24, 49, 2, 343, 0)
localtime.clock_time = lambda: (21, 24, 49)
localtime.is_set = lambda: False
alarms.next_alarm = lambda: (0, {"hour": 7, "minute": 15})
la = None
kept_fresh = []
forecast.keep_fresh = kept_fresh.append


def check(ok, message):
    if not ok:
        print("FAILED:", message)
        if la is not None:
            la.stop()
        sys.exit(1)


def settle():
    for _ in range(8):
        _headless.advance(20)
        multimer.pump()


def labels(obj):
    text = []
    for index in range(obj.get_child_count()):
        child = obj.get_child(index)
        if child.has_flag(lv.obj.FLAG.HIDDEN):
            continue
        if child.check_type(lv.label_class):
            text.append(child.get_text())
        text.extend(labels(child))
    return text


def shot(name):
    if SHOTS:
        _headless.refresh()
        _headless.save_raw(data.join(SHOTS, name + ".raw"), W, H)


def saved_face(scope):
    with open(data.join(scope.data_dir, "face.json")) as file:
        return file.read()


def swipe(x0, x1):
    _headless.touch(x0, H // 2, True)
    for step in range(1, 9):
        _headless.touch(x0 + (x1 - x0) * step // 8, H // 2, True)
    _headless.touch(x1, H // 2, False)
    settle()


la = Launcher(App.current() or App(), home="home", min_free=0, min_block=0)
la.scan(_ROOT + "/apps")
# The surrounding shell and its actual Home button, with an empty Home screen.
la.add("home", __name__)


def main(scope):
    pass

la.shell = Shell(la)
check("clock" in la.info and la.info["clock"].get("tile", True), "Home offers a Clock tile")
if MODE == "migrate":
    old = data.app_dir("watch")
    with open(data.join(old, "face.json"), "w") as f:
        f.write('{"face": "Swiss Rail"}')
    with open(data.join(data.root(), ".hidden_apps.json"), "w") as f:
        f.write('{"watch": "hidden before update"}')
    check(la.hidden().get("clock") == "hidden before update", "hidden Watch becomes hidden Clock")
    folder = data.join(data.root(), "leftover")
    for name in ("watch", "clock"):
        manifest = data.makedirs(data.join(folder, name))
        with open(data.join(manifest, "app.json"), "w") as f:
            f.write('{"name": "%s"}' % name)
    scanned = Launcher(la.app, home="watch")
    scanned.scan(folder)
    check("watch" not in tuple(scanned.names) and scanned.home == "clock", "Clock supersedes a leftover Watch app")
la.boot("clock")
settle()
scope = la.scope
view = scope.root.get_child(0)
dial = view.get_child(0)
check(kept_fresh == [scope], "Clock keeps the forecast fresh")
check("Setting the time" in labels(view), "an unset clock says it is setting the time")
check(sum("7:15" in text for text in labels(view)) == 1, "the next alarm is shown once")
localtime.is_set = lambda: True
time.sleep(0.23)
settle()
check("Setting the time" not in labels(view), "the notice clears once set")

if MODE == "migrate":
    check("HELVETICA" in labels(dial), "the old Watch face carries over")
    check("Swiss Rail" in saved_face(scope), "a migrated choice is saved under Clock")
    with open(data.join(old, "face.json"), "w") as f:
        f.write('{"face": "Tank"}')
    la.stop()
    la.boot("clock")
    settle()
    check("HELVETICA" in labels(la.scope.root), "a later Watch file never overrides Clock")
elif MODE == "reopen":
    check("9:24:49 PM" in labels(dial), "a new process opens on the saved hybrid face")
    shot("app-hybrid")
else:
    check((dial.get_width(), dial.get_height()) == (W, H), "the analog dial fills the rectangle")
    check("CHRONOMETER" in labels(dial), "Grand Classic is the app default")
    shot("app-default")

    _headless.touch(W // 2, H // 2, True, 50)
    _headless.touch(W // 2, H // 2, False, 50)
    settle()
    check(scope.root.get_child_count() == 1 and not view.has_flag(lv.obj.FLAG.HIDDEN),
          "tapping an app never opens the wheel")

    swipe(W // 4, W * 3 // 4)
    check("9:24:49 PM" in labels(dial), "swiping right changes to the hybrid face")
    check((dial.get_width(), dial.get_height()) == (H, H), "the hybrid dial is square")
    check(dial.get_x() == (W - H) // 2, "the hybrid dial is centred")
    _headless.pointer().delete()
    keys.push(lv.KEY.RIGHT)
    settle()
    check("CHRONOMETER" in labels(dial), "the right key moves to the next face")
    _headless.wheel(group)
    _headless._wheel["pressed"] = True
    settle()
    _headless._wheel["pressed"] = False
    settle()
    _headless.turn(-1)
    settle()
    check("9:24:49 PM" in labels(dial), "turning the encoder changes faces")
    la.shell.home_button.send_event(lv.EVENT.CLICKED, None)
    for _ in range(20):
        time.sleep(0.01)
        settle()
        if la.current == "home":
            break
    check(la.current == "home", "the Shell's Home button still goes Home")

la.stop()
print("clock app contract: ok")
