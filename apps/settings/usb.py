# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' USB page: what this board is to a computer it's plugged into.

Open USB port to change what the board offers over USB, from a keyboard
or a gamepad to a webcam or a sound card. The card shows what's chosen now.
The input switches choose whether to use new devices automatically.
"""

from . import pages

pages._connections("USB", "What this board is to a computer",
                   ("keys.out", "pointer.out", "gamepad.out", "net.out", "camera.out",
                    "soundcard.out"), ("usb",), target=("usb:local", "USB port"))


@pages.card("USB", pages._has_auto)
def _auto_inputs(scope, parent):
    box = pages.box(parent, "New input devices")
    registry = pages._registry()
    pages._auto_switch(box, registry, "Use new gamepads", ("gamepad",))
    pages._auto_switch(box, registry, "Use new keyboards and mice", ("keys", "pointer"))
    pages._auto_switch(box, registry, "Use new MIDI devices", ("midi.in",))
    return box
