# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check app layouts under the touch shell on narrow, round and wide screens."""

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

    def fps(self):
        return {"fps": 9.5, "present_ms": 0.1, "busy": 0}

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
ROUND = os.getenv("SMALL_SCREEN_ROUND", "1") != "0"
Board.round = ROUND
SHOTS = os.getenv("SMALL_SCREEN_SHOTS")
DATA = os.getenv("APPKIT_DATA")
if not DATA:
    raise ValueError("Set APPKIT_DATA to a private test directory")
Board.width, Board.height = W, H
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
app_names = ("clock", "home", "camera", "nowplaying", "files", "chess", "link", "settings")
if W == H and ROUND:
    # Enough Audio tiles for a second page on the watch.
    app_names += ("info", "card", "mediaplayer", "spotify", "multifx", "synthstation", "midiengine", "midicontroller")
ALL_APP_SIZES = {
    (170, 320): 5,
    (320, 170): 4,  # The shorter Now Playing title leaves room for four tiles.
    (240, 240): 3,
    (240, 320): 6,
    (320, 240): 6,
    (480, 336): 8,
    (480, 480): 9,
    (640, 360): 8,
}
CHECK_ALL = (W, H) in ALL_APP_SIZES and not (W == H and ROUND)
if CHECK_ALL:
    # Every app, so the longest titles meet the grid's columns and tile size.
    def has_manifest(folder):
        try:
            return "app.json" in os.listdir(_ROOT + "/apps/" + folder)
        except OSError:  # a file, not an app's folder
            return False

    app_names = tuple(sorted(n for n in os.listdir(_ROOT + "/apps") if has_manifest(n)))
for name in app_names:
    la.add(name, "apps." + name)
    with open(_ROOT + "/apps/" + name + "/app.json") as manifest:
        la.info[name] = json.load(manifest)
if (W, H) == (800, 480):
    # One very long user title must not collapse a wide screen's large grid.
    la.info["clock"]["title"] = "My Favourite World Clock and Alarm Panel Program"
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


def inside_circle(obj, name):
    x1, y1, x2, y2 = bounds(obj)
    radius = W / 2
    check(all((x + 0.5 - radius) ** 2 + (y + 0.5 - radius) ** 2 <= radius ** 2
              for x in (x1, x2) for y in (y1, y2)),
          "%s %r runs off the circle" % (name, bounds(obj)))


def inside(obj, parent, name):
    x1, y1, x2, y2 = bounds(obj)
    left, top, right, bottom = bounds(parent)
    check(left <= x1 <= x2 <= right and top <= y1 <= y2 <= bottom,
          "%s %r is clipped by %r" % (name, bounds(obj), bounds(parent)))
    inside_circle(obj, name)


def check_home():
    tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
    bar = tv.get_tab_bar()
    inside_circle(tv, "Home")
    inside_circle(bar, "Home tabs")
    if W == 240:
        left, top, right, bottom = bounds(bar)
        drag(right - 8, left + 8, (top + bottom) // 2)
        check(bar.get_scroll_x() > 0, "a swipe reveals more tabs on the watch")
    for i, name in enumerate(("Audio", "Desk", "Games", "Link", "System", "Video")):
        tv.set_active(i, False)
        tab = bar.get_child(i)
        tab.scroll_to_view(False)
        refresh()
        check(tab.get_child(0).get_text() == name, "%s has its full tab label" % name)
        inside(tab, bar, name)
        inside(tab.get_child(0), tab, name + " label")
        page = tv.get_content().get_child(i)
        strip = page.get_child(0)
        for j in range(1, page.get_child_count()):
            inside(page.get_child(j), page, name + " dot")
        if name == "Audio":
            check(strip.get_child_count() == 2, "Home pages eight Audio tiles in two groups of four")
        for j in range(strip.get_child_count()):
            strip.scroll_to_x(j * strip.get_width(), False)
            refresh()
            card = strip.get_child(j).get_child(0)
            inside(card, strip, name + " card")
            for k in range(card.get_child_count()):
                tile = card.get_child(k)
                inside(tile, card, name + " tile")
                icon, title = tile.get_child(0), tile.get_child(1)
                inside(icon, tile, name + " icon")
                inside(title, tile, name + " title")
                check(not overlaps(icon, title), "%s icon overlaps its title" % name)


def check_names(text_width, expected_per_page=None):
    """Every app's title shows in full, whole lines inside its tile, clear of its icon."""
    titles = {la.info[name]["title"] for name in la.names if la.info[name].get("tile", True)}
    tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
    bar = tv.get_tab_bar()
    shown = set()
    for i in range(bar.get_child_count()):
        tv.set_active(i, False)
        refresh()
        strip = tv.get_content().get_child(i).get_child(0)
        for j in range(strip.get_child_count()):
            strip.scroll_to_x(j * strip.get_width(), False)
            refresh()
            card = strip.get_child(j).get_child(0)
            if expected_per_page is not None and i == 0 and j == 0:
                check(card.get_child_count() == expected_per_page,
                      "Audio page 1 has %d tiles, expected %d" % (card.get_child_count(), expected_per_page))
            for k in range(card.get_child_count()):
                tile = card.get_child(k)
                icon, title = tile.get_child(0), tile.get_child(1)
                text = title.get_text()
                font = title.get_style_text_font(0)
                shown.add(text.replace("\n", " "))
                check(text.replace("\n", " ") in titles, "%r is cut short" % text)
                check(all(text_width(line, font) <= title.get_width() for line in text.split("\n")),
                      "%r is wider than its label" % text)
                check(title.get_height() >= font.line_height * (text.count("\n") + 1),
                      "%r has no room for all its lines" % text)
                left, top, right, bottom = bounds(tile)
                x1, y1, x2, y2 = bounds(title)
                check(left <= x1 <= x2 <= right and top <= y1 <= y2 <= bottom, "%r is clipped by its tile" % text)
                check(not overlaps(icon, title), "%r overlaps its icon" % text)
    check(shown == titles, "Home shows %s, not every app" % sorted(titles - shown))


def check_children(parent, name):
    for i in range(parent.get_child_count()):
        child = parent.get_child(i)
        inside(child, parent, name)
        check_children(child, name)


def check_info(rows):
    button = label(la.scope.root, "Tap  ").get_parent()
    left, top, right, bottom = bounds(button)
    tap((left + right) // 2, (top + bottom) // 2)
    refresh()
    check(label(la.scope.root, "Tap  1") is not None, "Info counts a tap")

    details = label(la.scope.root, "Memory").get_parent().get_parent()
    page = details.get_parent()
    for i in range(page.get_child_count() - 1):
        child = page.get_child(i)
        inside(child, page, "Info readings")
        check_children(child, "Info readings")
    inside_circle(details, "Info details")
    for i, (key, _) in enumerate(rows):
        row = details.get_child(i)
        check(not row.has_flag(lv.obj.FLAG.HIDDEN), "Info can show " + key)
        row.scroll_to_view(False)
        refresh()
        inside(row, details, "Info " + key)
        inside(row.get_child(0), row, "Info " + key + " label")
        inside(row.get_child(1), row, "Info " + key + " value")
    if W == 480:
        label(page, "More").get_parent().send_event(lv.EVENT.CLICKED, None)
        refresh()
        buttons = label(la.scope.root, "Largest block").get_parent().get_parent()
        inside_circle(buttons.get_parent(), "Info More")
        inside(buttons, buttons.get_parent(), "Info More buttons")
        check_children(buttons, "Info More button")


la.start("home")
settle()
shot("home")
if W == H and ROUND:
    check_home()
if (W, H) == (800, 480):
    tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
    bar = tv.get_tab_bar()
    for i in range(bar.get_child_count()):
        if bar.get_child(i).get_child(0).get_text() == "Desk":
            tv.set_active(i, False)
            refresh()
            card = tv.get_content().get_child(i).get_child(0).get_child(0).get_child(0)
            tile = card.get_child(0)
            check(tile.get_height() >= 100 and tile.get_child(0).get_width() == 48,
                  "800x480 keeps its large 48 px tiles even with a long title: %dx%d icon %d"
                  % (tile.get_width(), tile.get_height(), tile.get_child(0).get_width()))
            break
if CHECK_ALL:
    from apps.home import text_width

    if max(W, H) <= 320:
        check_names(text_width, ALL_APP_SIZES[(W, H)])
    else:
        tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
        card = tv.get_content().get_child(0).get_child(0).get_child(0).get_child(0)
        check(card.get_child_count() == ALL_APP_SIZES[(W, H)],
              "%dx%d Audio page 1 has %d tiles, expected %d"
              % (W, H, card.get_child_count(), ALL_APP_SIZES[(W, H)]))
    if (W, H) in ((320, 170), (240, 240)):
        # When Home is the launcher itself (no shell title row under the cap),
        # its own compact header leaves room for four tiles at both sizes.
        la.stop()
        la.home = "home"
        la.start("home")
        settle()
        check_names(text_width, 4)
        la.stop()
        la.home = "clock"
        la.start("home")
        settle()
    if (W, H) in ((170, 320), (240, 320), (240, 240)):
        tv = find(la.scope.root, lambda obj: obj.check_type(lv.tabview_class))
        tabs = tv.get_tab_bar()
        names = ("Audio", "Desk", "Games", "Link", "System", "Video")
        for i, name in enumerate(names):
            button = tabs.get_child(i)
            lbl = button.get_child(0)
            check(lbl.get_text() == name and button.get_width() >= text_width(name, lbl.get_style_text_font(0)) + 4
                  and bounds(button)[0] <= bounds(lbl)[0] <= bounds(lbl)[2] <= bounds(button)[2],
                  "the %s tab has room for its full label" % name)
        if (W, H) == (170, 320):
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
if W == H and ROUND:
    hide = label(state.body, "Hide from Home")
    box = msg.get_parent()
    inside_circle(box, "Camera message area")
    inside(msg, box, "Camera retry")
    inside(hide.get_parent(), box, "Camera hide button")
    inside(hide, hide.get_parent(), "Camera hide label")
    check(not overlaps(msg, la.shell.home_button), "Camera message clears Home")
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
    # Restore Now Playing as the wheel's selection when Clock reopens.
    la.scope.store("clock")["app"] = "nowplaying"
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
    name = label(la.scope.root, "Now Play")  # The wheel can end the title in dots.
    check(name is not None and name.get_height() == name.get_style_text_font(0).line_height,
          "the narrow wheel keeps its title on one line")
    check(la.shell.home_button.has_flag(lv.obj.FLAG.HIDDEN), "Clock as the launcher hides the shell button")

if (W, H) in ((240, 240), (320, 170)):
    from applibs import app as appkit, setup

    real_host, real_pending = appkit.host, setup.pending
    appkit.host = lambda: "board"
    setup.pending = lambda: True
    la.add("setup", "apps.setup")
    la.switch("home")
    settle()
    root = la.scope.root
    tv = find(root, lambda obj: obj.check_type(lv.tabview_class))
    start, dismiss = label(root, "Start"), label(root, "Not now")
    check(start and dismiss and bounds(dismiss)[3] < bounds(tv)[1], "the offer sits above the launcher")
    page = tv.get_content().get_child(tv.get_tab_active())
    tile = find(page, lambda obj: obj.check_type(lv.button_class))
    check(tile is not None and tile.get_height() >= 24, "an app tile still has room for its icon")
    appkit.host, setup.pending = real_host, real_pending

if W == H and ROUND:
    la.switch("info")
    settle()
    shot("info")
    from apps import info, settings

    check_info(info.ROWS)
    del info

    # Include pages whose hardware isn't present on the desktop.
    settings.pages.pages = lambda: settings.pages.PAGES
    la.add("setup", "apps.setup")
    la.switch("settings")
    settle()
    view = settings.view
    _, view_top, _, view_bottom = bounds(view.list)
    for title, _ in settings.pages.PAGES:
        row = view.rows[title]
        row.scroll_to_view(False)
        refresh()
        _, top, _, bottom = bounds(row)
        check(view_top <= top <= bottom <= view_bottom, "%s is clipped by the list" % title)
        for i, name in enumerate(("icon", "label")):
            inside(row.get_child(i), row, "%s %s" % (title, name))

la.stop()
print("Small screen %dx%d: %d failed" % (W, H, len(failures)))
sys.exit(1 if failures else 0)
