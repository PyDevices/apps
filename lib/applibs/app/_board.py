# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check which hardware roles the board declares."""

import sys


def _has_role(name):
    """On MicroPython, trust the board config when one is available."""
    if sys.implementation.name != "micropython":
        return True
    try:
        from boarddev import has_role
    except ImportError:  # older OmniPython
        try:
            from board_peripherals import PERIPHERALS
        except ImportError:
            return True
        return name in PERIPHERALS
    return has_role(name)
