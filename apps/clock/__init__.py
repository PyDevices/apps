# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show the time at your chosen place on any of nine faces.

Swipe sideways to change faces. On a desk clock, swipe up or down to
change faces and sideways to switch between Clock and Weather. In the
app, arrow keys also change faces. Press the encoder to start or stop
turning through the faces. Your face choice is kept across restarts.

When Clock is Home, the face also shows a line of glances. Tap, swipe up
or press Enter for the app wheel. Tap its time, swipe sideways or leave
it idle to return to the face. The Shell's Home button brings you back
to the face from any other app.
"""

import lvgl as lv

from applibs.app import keys
from applibs.app.boardshell import DeskShell
from applibs.app.shell import is_round
from applibs.time import alarms, forecast, localtime
from applibs.ui import look as ui

from . import faces, home

TICK_MS = 200
_ALARM_MS = 2000
_GLANCE_MS = 5000
_FACE_NAME_MS = 7500


def alarm_text():
    """A bell and the next alarm's time while one is set."""
    found = alarms.next_alarm()
    if found is None:
        return ""
    a = found[1]
    return "%s %s" % (lv.SYMBOL.BELL, alarms.clock_text(a["hour"], a["minute"]))


def fill_behind(view, dial):
    """Extend the face's background from its dial to the screen edges."""
    view.set_style_bg_color(dial.get_style_bg_color(lv.PART.MAIN), 0)
    view.set_style_bg_opa(dial.get_style_bg_opa(lv.PART.MAIN), 0)


def _surface(parent, size):
    obj = ui.plain(lv.obj(parent))
    obj.set_size(*size)
    return obj


def main(scope):
    launcher = scope.launcher
    desk = launcher is not None and isinstance(launcher.shell, DeskShell)
    is_home = launcher is not None and scope.name == launcher.home and not desk
    w, h = scope.size
    side = min(w, h)
    scope.root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    scope.root.set_style_bg_color(lv.color_hex(0), 0)
    scope.root.set_style_bg_opa(lv.OPA.COVER, 0)
    view = _surface(scope.root, scope.size)
    dial = _surface(view, scope.size)
    caption = home.Caption(view, scope.size)
    small_font = getattr(lv, "font_montserrat_12", None) or ui.tiny
    bell = ui.label(view, "", small_font if side < 320 else lv.font_montserrat_16)
    waiting = ui.label(view, "Setting the time", small_font if side < 240 else lv.font_montserrat_16)
    catch = _surface(view, scope.size)
    catch.add_flag(lv.obj.FLAG.CLICKABLE)

    name = faces.load(scope, faces.DEFAULT if is_home else faces.APP_DEFAULT)
    face = None
    status_in = 0
    name_for = 0
    swiped = False

    def show_face():
        nonlocal face
        hybrid = name == faces.HYBRID
        size = (side, side) if hybrid or is_round() else scope.size
        dial.clean()
        dial.set_size(*size)
        dial.center()
        face = faces.make(name, dial, size)
        fill_behind(view, dial)
        color = ui.WHITE if hybrid else lv.color_hex(face.skin["second"])
        for label in (waiting, bell):
            label.set_style_text_color(color, 0)
        waiting.align(lv.ALIGN.CENTER, 0, -side // 10 if hybrid else min(70, side // 5))
        bell_offset = 19 if side < 320 else 22
        if hybrid:
            bell_offset = 29
        bell.align(lv.ALIGN.CENTER, 0, -side * bell_offset // 100)

    def refresh():
        glances = is_home and home.shows_glances()
        alarm = alarm_text()
        if alarm and not glances:
            bell.set_text(alarm)
            bell.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            bell.add_flag(lv.obj.FLAG.HIDDEN)
        hybrid = name == faces.HYBRID
        text = name
        if not name_for:
            text = home.glances(alarm, not hybrid) if glances else ""
        caption.show(text, hybrid)

    def turn(step):
        nonlocal name, name_for
        names = faces.names()
        name = names[(names.index(name) + step) % len(names)]
        show_face()
        faces.save(scope, name)
        name_for = _FACE_NAME_MS
        refresh()

    keys.join(catch, ring=False)
    if is_home:
        def return_to_face():
            nonlocal name_for, status_in
            name_for = 0
            status_in = 0
            refresh()

        open_wheel, wheel_tick = home.app_wheel(scope, view, catch, return_to_face)

        def pressed(_event):
            nonlocal swiped
            swiped = False

        def tapped(_event):
            if not swiped:
                open_wheel()

        def key(event):
            if event.get_key() == lv.KEY.ENTER:
                open_wheel()

        catch.add_event_cb(pressed, lv.EVENT.PRESSED, None)
        catch.add_event_cb(tapped, lv.EVENT.CLICKED, None)
        catch.add_event_cb(key, lv.EVENT.KEY, None)
    else:
        keys.turns(catch, turn)
        if lv.group_get_default() is not None:
            lv.group_focus_obj(catch)

    def gesture(_event):
        nonlocal swiped
        direction = lv.indev_active().get_gesture_dir()
        swiped = True
        if desk:
            if direction in (lv.DIR.TOP, lv.DIR.BOTTOM):
                turn(1 if direction == lv.DIR.TOP else -1)
        elif direction in (lv.DIR.LEFT, lv.DIR.RIGHT):
            turn(1 if direction == lv.DIR.LEFT else -1)
        elif is_home and direction == lv.DIR.TOP:
            open_wheel()

    # LVGL sends the gesture to the first parent that stops it bubbling.
    if desk:
        view.add_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        catch.add_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        scope.root.add_event_cb(gesture, lv.EVENT.GESTURE, None)
    else:
        catch.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        catch.add_event_cb(gesture, lv.EVENT.GESTURE, None)

    def tick(_timer=None):
        nonlocal status_in, name_for
        if view.has_flag(lv.obj.FLAG.HIDDEN):
            wheel_tick()
            return
        face.update_time()
        if localtime.is_set():
            waiting.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            waiting.remove_flag(lv.obj.FLAG.HIDDEN)
        status_in -= TICK_MS
        if name_for:
            name_for = max(0, name_for - TICK_MS)
            if not name_for:
                status_in = 0
        if status_in <= 0:
            status_in = _GLANCE_MS if is_home and home.shows_glances() else _ALARM_MS
            refresh()

    show_face()
    scope.every(TICK_MS, tick)
    tick()
    forecast.keep_fresh(scope)
