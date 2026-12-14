# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show the board's glance line and open the app wheel from Clock."""

import sys

import lvgl as lv
from applibs.app import clock as appclock, launcher as running, wifi as net
from applibs.app.shell import is_round
from applibs.time import localtime
from applibs.ui import look as ui
from applibs.ui.bar import battery_percent, board_battery
from applibs.ui.wheel import AppWheel

from . import faces

DEFAULT_COLOR = "#44505E"
WHEEL_IDLE_MS = 8000
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def in_order(info, hidden=()):
    """``[(name, title, category, icon, colour), ...]``: the apps Home puts
    on its tabs, in the same order, from each app's ``app.json``. An app
    with no icon gets the "apps" icon rather than stopping the wheel."""
    by_category = {}
    for name in sorted(info):
        entry = info[name]
        if not entry.get("tile", True) or name in hidden:
            continue
        category = entry.get("category") or "More"
        color = int(entry.get("color", DEFAULT_COLOR)[1:], 16)
        tile = (name, entry.get("title", name), category, entry.get("icon") or "apps", color)
        by_category.setdefault(category, []).append(tile)
    order = sorted(c for c in by_category if c != "More")
    if "More" in by_category:
        order.append("More")
    return [tile for c in order for tile in by_category[c]]


def _role(name):
    """The board's role *name*, or None where it hasn't one or it fails."""
    board = sys.modules.get("board_config")
    if board is None or name not in getattr(board, "PERIPHERALS", ()):
        return None
    try:
        return getattr(board, name)
    except Exception:
        return None


def _battery():
    try:
        return board_battery()
    except Exception:
        return None


def battery_text(battery):
    """``"82%"``, with ``" charging"`` while it charges, as the status bar
    reads it, or None with no reading."""
    if battery is None:
        return None
    try:
        pct = battery_percent(battery)
        charging = getattr(battery, "charging", False)
    except Exception:
        return None
    if pct is None:
        return None
    return "%d%%%s" % (pct, " charging" if charging else "")


def steps_text(accel):
    """``"1234 steps"`` where the accelerometer counts steps, else None."""
    if accel is None or not hasattr(accel, "steps"):
        return None
    try:
        if not getattr(accel, "features_running", True):
            return None
        return "%d steps" % accel.steps
    except Exception:
        return None


def network_text():
    """``"online"`` or ``"offline"``, from the board's network."""
    return "online" if net.ip() else "offline"


def shows_glances():
    """False in a browser page, where the line under the face has nothing of
    the board's to say."""
    return running.host() != "browser"


def glances(alarm, date=True):
    """The line under the face: the date unless the face shows it, then
    whatever the board can tell."""
    t = localtime.now()
    parts = ["%s %d %s" % (_WEEKDAYS[t[6] % 7], t[2], _MONTHS[(t[1] - 1) % 12])] if date else []
    for text in (alarm, battery_text(_battery()), steps_text(_role("accelerometer")), network_text()):
        if text:
            parts.append(text)
    return "  ".join(parts)


class Caption:
    """Fit a glance or a face name into the space its dial leaves for it."""

    def __init__(self, parent, size):
        self.w, self.h = size
        self.line = line = ui.label(parent, "", ui.tiny, ui.WHITE)
        line.set_style_bg_color(lv.color_hex(0x000000), 0)
        line.set_style_bg_opa(lv.OPA._60, 0)
        line.set_style_pad_hor(8, 0)
        line.set_style_radius(8, 0)
        line.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        line.set_long_mode(lv.label.LONG_MODE.DOTS)
        line.add_flag(lv.obj.FLAG.HIDDEN)

    def show(self, text, hybrid):
        line = self.line
        if not text:
            line.add_flag(lv.obj.FLAG.HIDDEN)
            return
        line.set_text(text)
        line.remove_flag(lv.obj.FLAG.HIDDEN)
        side = min(self.w, self.h)
        row = ui.tiny.line_height + (2 if hybrid else 4)
        if hybrid:
            top, bottom = faces.clear_band(side)
            y = (self.h - side) // 2 + (top + bottom - row) // 2
        else:
            y = self.h * 4 // 5 - ui.tiny.line_height // 2
        line.set_style_pad_ver(1 if hybrid else 2, 0)
        line.set_height(row if hybrid else lv.SIZE_CONTENT)
        width = self.w - 16
        if is_round():
            far = max(abs(side / 2 - y), abs(side / 2 - y - row))
            half = int(max(0, (side / 2 - 8) ** 2 - far ** 2) ** 0.5)
            width = max(60, 2 * half)
        line.set_style_max_width(width, 0)
        line.set_width(lv.SIZE_CONTENT)
        line.update_layout()
        line.align(lv.ALIGN.TOP_MID, 0, y)


def app_wheel(scope, face_view, catch, refresh):
    """Build the Home wheel and return its open and tick callbacks."""
    w, h = scope.size
    kept = scope.store()
    wheel_view = lv.obj(scope.root)
    wheel_view.remove_style_all()
    wheel_view.set_size(w, h)
    wheel_view.remove_flag(lv.obj.FLAG.SCROLLABLE)
    wheel_view.add_flag(lv.obj.FLAG.HIDDEN)
    wheel_view.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
    launcher = scope.launcher
    apps = in_order(launcher.info, tuple(launcher.hidden()) + (scope.name,))
    names = [a[0] for a in apps]
    at = names.index(kept["app"]) if kept.get("app") in names else 0
    wheel = AppWheel(wheel_view, w, h, apps, scope.switch, at, ui.WHITE, ui.MUTED, ui.font, ui.tiny)
    clock = ui.label(wheel_view, "", ui.small, ui.MUTED)
    clock.add_flag(lv.obj.FLAG.CLICKABLE)
    clock.set_ext_click_area(12)
    clock.align(lv.ALIGN.TOP_MID, 0, 6 if not is_round() else max(6, h // 16))

    def selected(i):
        if 0 <= i < len(apps):
            kept["app"] = apps[i][0]

    wheel.on_select = selected
    selected(wheel.selected)

    opened = 0

    def update_time():
        t = localtime.now()
        clock.set_text(appclock.clock_text(t[3], t[4]))

    def open_wheel():
        nonlocal opened
        update_time()
        face_view.add_flag(lv.obj.FLAG.HIDDEN)
        wheel_view.remove_flag(lv.obj.FLAG.HIDDEN)
        opened = lv.tick_get()
        if lv.group_get_default() is not None:
            lv.group_focus_obj(wheel.cont)

    def close_wheel():
        wheel_view.add_flag(lv.obj.FLAG.HIDDEN)
        face_view.remove_flag(lv.obj.FLAG.HIDDEN)
        if lv.group_get_default() is not None:
            lv.group_focus_obj(catch)
        refresh()

    def wheel_gesture(_event):
        indev = lv.indev_active()
        if indev.get_gesture_dir() in (lv.DIR.LEFT, lv.DIR.RIGHT):
            indev.wait_release()
            close_wheel()

    wheel_view.add_event_cb(wheel_gesture, lv.EVENT.GESTURE, None)
    wheel.cont.add_event_cb(wheel_gesture, lv.EVENT.GESTURE, None)
    clock.add_event_cb(lambda e: close_wheel(), lv.EVENT.CLICKED, None)

    group = lv.group_get_default()
    if group is not None:
        group.add_obj(wheel.cont)
        lv.group_focus_obj(catch)

    def tick():
        update_time()
        disp = lv.display_get_default()
        if (disp is not None and disp.get_inactive_time() > WHEEL_IDLE_MS
                and lv.tick_elaps(opened) > WHEEL_IDLE_MS):
            close_wheel()

    return open_wheel, tick
