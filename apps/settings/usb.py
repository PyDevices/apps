# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' USB page: what this board is to a computer it's plugged into.

Open USB port to change what the board offers over USB, from a keyboard
or a gamepad to a webcam or a sound card. The card shows what's chosen now.
A computer without a USB device provider leaves out this page.
"""

from . import pages

pages._connections("USB", "What this board is to a computer",
                   ("keys.out", "pointer.out", "gamepad.out", "net.out", "camera.out",
                    "soundcard.out"), ("usb",), target=("usb:local", "USB port"))
