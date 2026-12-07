# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' USB page: what this board is to a computer it's plugged into.

A keyboard, a mouse, a gamepad, a network adapter or a webcam, each chosen
in the picker's list for it. A computer has no such page.
"""

from . import pages

pages.connections("USB", "What this board is to a computer",
                  ("keys.out", "pointer.out", "gamepad.out", "net.out", "camera.out"))
