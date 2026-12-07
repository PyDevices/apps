# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Storage page: the drives this device can use, and sharing one
over USB.

Storage lists the board's flash, its SD card and a USB flash drive, and
choosing one mounts it. Share over USB is the board as a drive to a
computer.
"""

from . import pages

pages.connections("Storage", "Drives", ("storage", "storage.out"))
