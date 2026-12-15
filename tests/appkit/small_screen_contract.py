# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Exercise Home, Camera and Clock on a narrow panel and Settings on round panels."""

import json
import os
import sys
import time

_HERE = __file__.rsplit("/", 1)[0]
_ROOT = _HERE + "/../.."
sys.path[:0] = [_ROOT + "/lib", _ROOT, _HERE + "/.."]

try:
    import lvgl as lv
except ImportError as exc:
    print("can't run the small-screen checks:", exc)
    sys.exit(2)

import multimer
from appdev import App
from applibs.app import clock, connections, data
from applibs.app.boardshell import TouchLauncher, TouchShell
from applibs.time import forecast, localtime
from applibs.ui import bar
from _headless import advance, display, pointer, refresh, save_raw, touch


class Board:
    round = True

    def framebuffers(self):
        return None


class BoardConfig:
    display_drv = Board()


class Peripherals:
    pass


class Battery:
    percent = 100
    charging = False


def tap(x, y):
    touch(x, y, True, 50)
    touch(x, y, False, 50)


def drag(x0, x1, y):
    touch(x0, y, True, 50)
    for x in range(x0, x1, -12):
        touch(x, y, True, 30)
    touch(x1, y, False, 50)
    settle()


def settle():
    for _ in range(12):
        advance(20)
        multimer.pump()


def bounds(obj):
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2, a.y2


def overlaps(a, b):
    x1, y1, x2, y2 = bounds(a)
    u1, v1, u2, v2 = bounds(b)
    return x1 <= u2 and u1 <= x2 and y1 <= v2 and v1 <= y2


def find(obj, predicate):
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        if not child.has_flag(lv.obj.FLAG.HIDDEN):
            if predicate(child):
                return child
            match = find(child, predicate)
            if match is not None:
                return match
    return None


def label(obj, prefix):
    return find(obj, lambda child: child.check_type(lv.label_class) and child.get_text().startswith(prefix))


W, H = (int(n) for n in os.getenv("SMALL_SCREEN_SIZE", "170x320").split("x"))
SHOTS = os.getenv("SMALL_SCREEN_SHOTS")
DATA = os.getenv("APPKIT_DATA")
if not DATA:
    raise ValueError("Set APPKIT_DATA to a private test directory")
display(W, H)
pointer()
sys.modules["board_config"] = BoardConfig()
sys.modules["board_peripherals"] = Peripherals()
connections.register = lambda registry=None: []
forecast.keep_fresh = lambda scope: None
localtime.is_set = lambda: True
localtime.now = lambda: (2026, 12, 14, 19, 35, 0, 0, 348, 0)
clock.local_time = localtime.now
bar.board_battery = lambda: Battery()
bar.net_item = lambda registry: bar.Item("net", lambda: ("wifi", None))

la = TouchLauncher(App(), home="clock")
for name in ("clock", "home", "camera", "btreceiver", "files", "chess", "link", "settings"):
    la.add(name, "apps." + name)
    with open(_ROOT + "/apps/" + name + "/app.json") as manifest:
        la.info[name] = json.load(manifest)
la.shell = TouchShell(la, data_root=DATA)
failures = []


def check(condition, message):
    if not condition:
        failures.append(message)
        print("FAILED:", message)


def shot(name):
    if SHOTS:
        refresh()
        save_raw(SHOTS + "/" + name + ".raw", W, H)


la.start("home")
settle()
shot("home")
if (W, H) == (170, 320):
    from apps.home import text_width

    tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
    tabs = tv.get_tab_bar()
    names = ("Audio", "Desk", "Games", "Link", "System", "Video")
    for i, name in enumerate(names):
        button = tabs.get_child(i)
        lbl = button.get_child(0)
        check(lbl.get_text() == name and button.get_width() >= text_width(name, lbl.get_style_text_font(0)) + 4
              and bounds(button)[0] <= bounds(lbl)[0] <= bounds(lbl)[2] <= bounds(button)[2],
              "the %s tab has room for its full label" % name)
    last = tabs.get_child(len(names) - 1)
    drag(W - 12, 12, H - 12)
    check(tabs.get_scroll_x() > 0, "a swipe scrolls the tab strip")
    if bounds(last)[2] >= W:
        drag(W - 12, 12, H - 12)
    x1, y1, x2, y2 = bounds(last)
    if 0 <= x1 <= x2 < W:
        tap((x1 + x2) // 2, (y1 + y2) // 2)
        settle()
    check(tv.get_tab_active() == len(names) - 1, "the last tab is reachable and can be tapped")
    shot("home-last-tabs")
    check(not overlaps(la.shell.home_button, la.shell.bar.root), "Home clears the status cap")
    del text_width

data.desktop = lambda *args: False
la.switch("camera")
settle()
shot("camera")
from apps import camera  # noqa: E402

state = camera.state
msg = label(state.body, "No camera:")
check(msg is not None and msg.get_text().endswith("Tap here to try again.")
      and label(state.body, "Hide from Home") is not None,
      "a missing camera offers retry and Hide from Home")
root = la.scope.root
check(not any(root.get_child(i).check_type(lv.button_class)
              and not root.get_child(i).has_flag(lv.obj.FLAG.HIDDEN)
              for i in range(root.get_child_count())),
      "no mode or settings button without a camera")
if (W, H) == (170, 320):
    from camera_contract import Sensor

    check(bounds(msg)[3] <= bounds(msg.get_parent())[3],
          "the full no-camera message and retry prompt fit on screen")
    # Plug in a camera and retry before exercising the mode picker.
    sys.modules["board_peripherals"].camera = Sensor().open
    camera.cam.save_folder = lambda: DATA
    # Keep the capture timer out of LVGL while the test drives it by hand.
    with multimer.hold():
        msg.send_event(lv.EVENT.CLICKED, None)
        state.step()
        refresh()
        mode = state.mode_label.get_parent()
        check(label(root, "Photo") is not None and not overlaps(la.shell.home_button, mode),
              "retry restores the Photo picker clear of Home")
        x1, y1, x2, y2 = bounds(mode)
        tap((x1 + x2) // 2, (y1 + y2) // 2)
        check(state.picker is not None and state.picker.is_open(), "Photo opens the mode picker")
        if state.picker is not None:
            state.picker.close()
        state.tune()
        del sys.modules["board_peripherals"].camera
        state._reopen()
        state.step()
        check(state.controls is None and label(root, "No camera:") is not None,
              "losing the camera closes settings and brings back retry")
    del state, camera
    x1, y1, x2, y2 = bounds(la.shell.home_button)
    tap((x1 + x2) // 2, (y1 + y2) // 2)
    time.sleep(0.02)
    settle()
    check(la.current == "clock", "the shell button still goes back to Clock")
else:
    del state, camera

if la.current != "clock":
    la.switch("clock")
settle()
tap(W // 2, H // 2)
settle()
shot("clock-wheel")
if (W, H) == (170, 320):
    name = label(la.scope.root, "Blueto")
    check(name is not None and name.get_height() == name.get_style_text_font(0).line_height,
          "the narrow wheel keeps its title on one line")
    check(la.shell.home_button.has_flag(lv.obj.FLAG.HIDDEN), "Clock as the launcher hides the shell button")

if W == H:
    from apps import settings

    # Include pages whose hardware isn't present on the desktop.
    settings.pages.pages = lambda: settings.pages.PAGES
    la.switch("settings")
    settle()
    view = settings.view
    radius = W / 2
    _, view_top, _, view_bottom = bounds(view.list)
    for title, _ in settings.pages.PAGES:
        row = view.rows[title]
        row.scroll_to_view(False)
        refresh()
        left, top, right, bottom = bounds(row)
        check(view_top <= top <= bottom <= view_bottom, "%s is clipped by the list" % title)
        for i, name in enumerate(("icon", "label")):
            box = bounds(row.get_child(i))
            x1, y1, x2, y2 = box
            check(left <= x1 <= x2 <= right and top <= y1 <= y2 <= bottom,
                  "%s %s %r runs off its row" % (title, name, box))
            check(all((x + 0.5 - radius) ** 2 + (y + 0.5 - radius) ** 2 <= radius ** 2
                      for x in (x1, x2) for y in (y1, y2)),
                  "%s %s %r runs off the circle" % (title, name, box))

la.stop()
print("Small screen %dx%d: %d failed" % (W, H, len(failures)))
sys.exit(1 if failures else 0)
