# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app: one label, under the name it had before a rename."""

import lvgl as lv


def main(scope):
    lv.label(scope.root).set_text("Hello")
