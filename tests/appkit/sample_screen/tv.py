# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app that goes on the second screen in Cast only, and opens the keyboard."""

import lvgl as lv
from applibs.app import keys

from . import seen


def main(scope):
    seen["tv"] = scope
    seen["tv_default"] = lv.display_get_default()
    lv.label(scope.root).set_text("On the TV")
    seen["keyboard"] = keys.keyboard()
