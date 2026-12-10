# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app with a button that says hello.

Needs: applibs.app and LVGL, as main.py in the example's folder says.

Run it: main.py in the example's folder opens it from the home screen.

Tested on: CPython 3.12 and the unix port of MicroPython 1.30 preview on
Linux, through main.py.
"""

import lvgl as lv


def main(scope):
    label = lv.label(scope.root)
    label.set_text("Press the button")
    label.align(lv.ALIGN.CENTER, 0, -40)

    button = lv.button(scope.root)
    button.center()
    lv.label(button).set_text("Hello")

    def on_click(event):
        label.set_text("Hello from applibs.app")

    button.add_event_cb(on_click, lv.EVENT.CLICKED, None)
