# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run fmsynth in a window on this computer, straight from this folder.

    python tools/run_desktop.py [--device NAME]

It opens the panel at 800 x 480, plays through the computer's speakers and
listens on every MIDI input the computer has. ``--device`` plays to the
output with that name instead of the default, such as ``"Speakers (USB
Audio)"``. With a name no output has, the app runs silent and prints the
names there are. Set ``OMNIPYTHON_WIDTH``, ``OMNIPYTHON_HEIGHT`` and
``OMNIPYTHON_SCALE`` first for another size.

Needs ``omnipython-desktop``, ``omnipython-lvgl``, ``omnipython-applibs``
(applibs.app and applibs.ui.controls) and an ``omnipython-audiodsp`` that has ``audiovoices``.
With no keyboard, ``python tools/play_midi.py`` plays a phrase into it.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
for name, value in (("OMNIPYTHON_WIDTH", "800"), ("OMNIPYTHON_HEIGHT", "480"), ("OMNIPYTHON_SCALE", "1")):
    os.environ.setdefault(name, value)

import applibs.app  # noqa: E402
import fmsynth.engine  # noqa: E402
from appdev import lvgl
app = lvgl.start()

if "--device" in sys.argv:
    fmsynth.engine.DEVICE = sys.argv[sys.argv.index("--device") + 1]

launcher = applibs.app.Launcher(app)
launcher.add("fmsynth", "fmsynth")
launcher.shell = applibs.app.Shell(launcher)
launcher.boot("fmsynth")
applibs.app.serve(app)
