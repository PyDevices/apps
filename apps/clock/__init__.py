# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Clock: an analog clock that fills the screen, on the time at your chosen place.

A bell and the next alarm's time show on the face while one is set (the
Alarms app).
"""

import lvgl as lv
from applibs.time import alarms
from applibs.time import forecast, localtime
from applibs.time.clockface import AnalogClock

FACE = "Grand Classic"
_TICK_MS = 200  # the second hand is at most this late
_ALARM_EVERY = 10  # ticks between looks at the next alarm


def alarm_text():
    """A bell and the next alarm's time while one is set, else ""."""
    found = alarms.next_alarm()
    if found is None:
        return ""
    a = found[1]
    return "%s %s" % (lv.SYMBOL.BELL, alarms.clock_text(a["hour"], a["minute"]))


def main(scope):
    root = scope.root
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    clock = AnalogClock(root, scope.size, localtime.clock_time, FACE)

    # A clock showing a wrong time looks right, so say so until it's been set.
    waiting = lv.label(root)
    waiting.set_text("Setting the time")
    waiting.set_style_text_color(lv.color_hex(clock.skin["second"]), 0)
    waiting.set_style_text_font(lv.font_montserrat_16, 0)
    waiting.align(lv.ALIGN.CENTER, 0, 70)

    # The next alarm, in the face's upper half, clear of the hands' hub.
    bell = lv.label(root)
    bell.set_style_text_color(lv.color_hex(clock.skin["second"]), 0)
    # Between the 12 and the dial's name: a smaller line on a small face.
    small = min(scope.size) < 320
    font = (getattr(lv, "font_montserrat_12", None) or getattr(lv, "font_montserrat_14", None)) if small else None
    bell.set_style_text_font(font or lv.font_montserrat_16, 0)
    bell.align(lv.ALIGN.CENTER, 0, -min(scope.size) * (19 if small else 22) // 100)
    looked = [0]

    def tick(_timer=None):
        looked[0] -= 1
        if looked[0] <= 0:
            looked[0] = _ALARM_EVERY
            bell.set_text(alarm_text())
        clock.update_time()
        if localtime.is_set():
            waiting.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            waiting.remove_flag(lv.obj.FLAG.HIDDEN)

    scope.every(_TICK_MS, tick)
    tick()
    # The board sets its clock and finds its timezone from its IP address when
    # it joins a network (applibs.app.wifi, applibs.time.localtime). A place chosen in
    # Weather wins: the forecast's reply gives that place's offset.
    forecast.keep_fresh(scope)
