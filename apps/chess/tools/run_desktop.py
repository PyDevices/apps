# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run Chess in a window on this computer, straight from this folder.

    python tools/run_desktop.py

It opens at 800 x 480. Set ``OMNIPYTHON_WIDTH``, ``OMNIPYTHON_HEIGHT`` and
``OMNIPYTHON_SCALE`` first for another size: the board fills what it gets,
from a 320 x 240 panel up.

Needs ``omnipython-desktop``, ``omnipython-lvgl`` and ``omnipython-applibs``
(applibs.app and applibs.ui), and for two players medialink from omnipython.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
for name, value in (("OMNIPYTHON_WIDTH", "800"), ("OMNIPYTHON_HEIGHT", "480"), ("OMNIPYTHON_SCALE", "1")):
    os.environ.setdefault(name, value)

import applibs.app  # noqa: E402
from appdev import lvgl
app = lvgl.start()

launcher = applibs.app.Launcher(app)
launcher.add("chess", "chess")
launcher.shell = applibs.app.Shell(launcher)
launcher.boot("chess")
applibs.app.serve(app)
