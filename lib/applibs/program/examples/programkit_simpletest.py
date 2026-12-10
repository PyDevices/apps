# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Say what the board offers, on its display, and count presses.

Board finds the display and the roles the board lists, Rows writes them as
lines of text on whatever display there is, and Press counts presses of any
key, touch screen or Boot button. The same lines are printed, and each
press adds one to the count on screen.

Needs: any board with a display set up in board_config, or one with only
board_peripherals and no display, or omnipython-desktop on a computer. A
computer has nothing for Press to hear, so its count stays at 0.

Run it:

    micropython programkit_simpletest.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

import time

from applibs.program import Board, Press, Rows

# Change these to match your setup.
RUN_S = 30  # how long to count presses, in seconds
ROLES = ("audio_out", "pcm_in", "sdcard", "boot_button")  # the roles to look for

# Find what the board has. A display gets lines of text; without one, the
# program only prints.
board = Board()
rows = Rows(board.display) if board.display is not None else None
press = Press(board)

# Say what was found, on the screen and in the terminal.
size = "%d x %d" % (board.display.width, board.display.height) if rows else "none"
roles = [role for role in ROLES if board.has(role)]
lines = ["applibs.program", "display: " + size, "roles: " + (", ".join(roles) or "none"),
         "press: " + (", ".join(press.sources) or "nothing to press")]
for text in lines:
    print(text)
if rows:
    rows.lines(0, lines)
    rows.send_all()

# Count presses for a while, putting the count on its own row.
presses = 0
end = time.time() + RUN_S
while time.time() < end:
    if press():
        presses += 1
        if rows:
            rows.line(len(lines), "presses: %d" % presses)
            rows.send()
    time.sleep(0.01)
print("presses:", presses)
