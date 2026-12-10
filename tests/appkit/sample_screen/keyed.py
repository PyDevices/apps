# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app for the surfaces' checks that takes keys: a focused field on the
TV that writes down each key and each press."""

import lvgl as lv
from applibs.app import keys

from . import seen


def main(scope):
    seen["keyed"] = scope
    seen["keys"] = []
    seen["presses"] = 0
    field = lv.obj(scope.root)
    field.set_size(400, 300)
    field.center()
    keys.join(field)
    lv.group_focus_obj(field)

    def key(e):
        seen["keys"].append(e.get_key())

    def pressed(e):
        seen["presses"] += 1

    field.add_event_cb(key, lv.EVENT.KEY, None)
    field.add_event_cb(pressed, lv.EVENT.CLICKED, None)
    seen["field"] = field
    seen["group_size"] = lv.group_get_default().get_obj_count()
