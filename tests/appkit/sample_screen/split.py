# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app for Split's checks: a button, a text field and a list to scroll, on the TV."""

import lvgl as lv
from applibs.app import keys

from . import seen


def main(scope):
    seen["split"] = scope
    seen["clicks"] = 0
    root = scope.root
    # Under the pointer where it starts, in the middle of the TV.
    button = lv.button(root)
    button.set_size(300, 200)
    button.center()
    lv.label(button).set_text("Click me")

    def clicked(e):
        seen["clicks"] += 1

    button.add_event_cb(clicked, lv.EVENT.CLICKED, None)
    # In the top-left corner, where a pointer pushed far up and left stops.
    field = lv.textarea(root)
    field.set_one_line(True)
    field.set_size(400, 60)
    field.set_pos(0, 0)
    keys.attach(field)
    # In the bottom-right corner, taller inside than out.
    box = lv.obj(root)
    box.set_size(400, 400)
    box.set_pos(880, 320)
    inner = lv.obj(box)
    inner.set_size(300, 1200)
    seen["button"] = button
    seen["field"] = field
    seen["box"] = box
