# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app that counts seconds. Its timer stops when the app closes.

Needs: applibs.app and LVGL, as main.py in the example's folder says.

Run it: main.py in the example's folder opens it from the home screen.

Tested on: CPython 3.12 and the unix port of MicroPython 1.30 preview on
Linux, through main.py.
"""

import lvgl as lv


def main(scope):
    label = lv.label(scope.root)
    label.center()
    seconds = [0]
    label.set_text("0 s")

    @scope.every(1000)
    def tick(timer):
        seconds[0] += 1
        label.set_text("%d s" % seconds[0])
