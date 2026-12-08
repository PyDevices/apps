# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app whose app.json says "second_screen": false, as Settings' does."""

import lvgl as lv

from . import seen


def main(scope):
    seen["board"] = scope
    lv.label(scope.root).set_text("On the board")
