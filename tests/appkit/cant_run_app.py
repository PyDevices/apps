# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app that can't run anywhere, for `showapps_contract.py`: it shows
the shared can't-run message, as an app missing its hardware does."""

from applibs.ui import look as ui


def main(scope):
    ui.missing(scope, "no radio for this", "Nowhere needs a radio this board doesn't have.")
