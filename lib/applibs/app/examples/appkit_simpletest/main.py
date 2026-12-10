# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run two apps from a home screen and switch between them with applibs.app.

The two apps are the folders in apps/: a counter that ticks once a second,
and a greeter with a button. applibs.app.run() finds them, shows a home screen
with a button for each, and closes one app completely before it opens the
next, so each app gets back the memory the last one used.

Needs: applibs.app, omnipython's appdev, and LVGL with a board_config that has a
display, which an OmniPython board package or omnipython-desktop provides.

Run it:

    cd lib/applibs/app/examples/appkit_simpletest
    micropython main.py

On a board, copy main.py and the apps folder to the board's root.

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.
"""

import applibs.app

# A home screen with a button for each app in ./apps. It runs until you
# close the window or reset the board.
applibs.app.run()
