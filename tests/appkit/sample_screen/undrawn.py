# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app for the surfaces' checks that says it draws its own surface, and has no ``split``."""

from . import seen


def main(scope):
    seen["undrawn"] = scope
