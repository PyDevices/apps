# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The home screen: it stays on the board."""

import lvgl as lv

from . import seen


def main(scope):
    seen["home"] = scope
    lv.label(scope.root).set_text("Home")
