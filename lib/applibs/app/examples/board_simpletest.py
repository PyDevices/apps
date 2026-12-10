# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Build a panel and a button in the touch board's look.

Puts the board's dark theme on the display, then a card with a title and a
count, and a button under it, all from applibs.ui.look. Each tap or click on
the button adds one to the count on screen and prints the new count.

Needs: LVGL and a board_config with a display, which an OmniPython board
package or omnipython-desktop provides. A touch screen or mouse to tap
the button.

Run it:

    micropython touchkit_simpletest.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

from appdev import lvgl
app = lvgl.start()  # (opens the display and LVGL)

import lvgl as lv

from applibs.ui import look as ui

# Change these to match your setup.
MARGIN = 16  # space round the card, in pixels
CARD_HEIGHT = 120

# Put the theme on the display, and find how wide the screen is.
ui.apply_theme()
screen = lv.screen_active()
width = lv.display_get_default().get_horizontal_resolution()

# A card holds a title and the count, in the theme's fonts and colours.
card = ui.box(screen, MARGIN, MARGIN, width - 2 * MARGIN, CARD_HEIGHT)
ui.label(card, "Taps", ui.small, ui.MUTED)
count = ui.label(card, "0", ui.huge, ui.WHITE)
count.align(lv.ALIGN.BOTTOM_LEFT, 0, 0)
taps = [0]


# The button adds one to the count each time it's tapped.
def tapped():
    taps[0] += 1
    count.set_text(str(taps[0]))
    print("taps:", taps[0])


button, _ = ui.button(screen, "Tap me", tapped, w=width - 2 * MARGIN, color=ui.ACCENT)
button.align_to(card, lv.ALIGN.OUT_BOTTOM_MID, 0, MARGIN)
print("board: card and button on a %d px wide screen" % width)

# It runs until you close the window.
app.run()
