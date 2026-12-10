# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show the desk clock's analog face on the local time.

Fills the screen with applibs.time.desk's AnalogClock in one of its skins and moves
the hands from applibs.time.localtime, the same clock the Clock app shows. The
program prints the skins it has and the time the hands show each minute,
which should match your computer's clock.

Needs: LVGL and a board_config with a display, which an OmniPython board
package or omnipython-desktop provides. A board needs its clock set first:
applibs.time.desk.run() does that when it joins Wi-Fi.

Run it:

    micropython deskkit_simpletest.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

from appdev import lvgl
app = lvgl.start()  # (opens the display and LVGL)

import lvgl as lv

from applibs.time import localtime
from applibs.time.clockface import AnalogClock

# Change these to match your setup.
SKIN = "Swiss Rail"  # any name AnalogClock.skin_names() lists
TICK_MS = 200  # the second hand is at most this late

# Build the clock to fill the screen, reading the local time.
screen = lv.screen_active()
display = lv.display_get_default()
size = (display.get_horizontal_resolution(), display.get_vertical_resolution())
clock = AnalogClock(screen, size, localtime.clock_time, SKIN)
print("skins:", ", ".join(AnalogClock.skin_names()))


# Move the hands, and print the time they show when the minute changes.
shown = {"minute": None}


def tick(_timer):
    clock.update_time()
    hour, minute, second = localtime.clock_time()
    if minute != shown["minute"]:
        shown["minute"] = minute
        print("%s shows %02d:%02d:%02d" % (SKIN, hour, minute, second))


timer = lv.timer_create(tick, TICK_MS, None)

# It runs until you close the window.
app.run()
