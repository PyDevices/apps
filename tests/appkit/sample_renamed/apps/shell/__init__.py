# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app no longer shipped, left behind on a device by an older install."""

import lvgl as lv


def main(scope):
    lv.label(scope.root).set_text("Hello")
