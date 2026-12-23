# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A sample app set's main.py, as a user writes it, plus the test's autopilot.

Run it under the supervisor, from this folder::

    python -m applibs.app.launcher -- micropython main.py

``tests/test_scripts.py`` does, and reads what ``autopilot`` logged.
"""

import sys

import autopilot

autopilot.plant()  # a planted fault, when the test asks for one

import applibs.app

autopilot.watch()  # drives the home screen once run() has it up

try:
    # A frozen-only run names a missing folder that cannot match installed apps.
    applibs.app.run(folder=sys.argv[1] if len(sys.argv) > 1 else "apps")
except Exception as exc:
    autopilot.crash(exc)  # logs it and ends the program
