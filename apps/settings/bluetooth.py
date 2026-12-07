# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Bluetooth page: the keyboards, mice and gamepads this device uses.

Each opens the picker's list for it, where a Bluetooth one is paired and
chosen, and a computer's own are listed beside them.
"""

from . import pages

pages.connections("Bluetooth", "Keyboards, mice and gamepads", ("keys", "pointer", "gamepad"))
