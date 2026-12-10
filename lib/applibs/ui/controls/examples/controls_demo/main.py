# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run the control panel as an applibs.app app.

applibs.app finds the one app in apps/, which hands its scope to
main(). That builds the panel against the mock adapter, and
applibs.app takes it down again, timer and all, when the app closes. On a desktop
the window opens in landscape at WIDTH x HEIGHT, the plug-in editor's size;
on a board the panel fills the board's own screen.

Needs: applibs.app, controls, audioinstruments's panel_view, omnipython's appdev, and LVGL with a
board_config that has a display.

Run it:

    cd lib/applibs/ui/controls/examples/controls_demo
    micropython main.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.
"""

import sys

from boarddev import env_get, env_set

# Change these to match your setup.
WIDTH = 800
HEIGHT = 480

# On a desktop, ask for a landscape window before anything opens the display.
# A size already in the environment wins, and a board keeps its own screen.
if getattr(sys, "platform", "") in ("linux", "darwin", "win32") and not env_get("OMNIPYTHON_WIDTH"):
    env_set("OMNIPYTHON_WIDTH", WIDTH)
    env_set("OMNIPYTHON_HEIGHT", HEIGHT)

import applibs.app  # noqa: E402

# Run the controls demo app on its own, with no home screen.
applibs.app.run("controls_demo")
