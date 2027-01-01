# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings for input devices plugged into or paired with this board."""

import sys

from applibs.app import connections

from . import pages


def _has_inputs():
    if sys.platform in connections.HOSTS + connections.BROWSERS + ("android",):
        return False
    providers = connections.register()
    return any(name in providers for name in ("usb.host", "bthid", "midiports")) and pages._has_auto()


@pages.card("Input devices", _has_inputs)
def _auto_inputs(scope, parent):
    box = pages.box(parent, "New input devices")
    registry = pages._registry()
    pages._auto_switch(box, registry, "Use new gamepads", ("gamepad",))
    pages._auto_switch(box, registry, "Use new keyboards and mice", ("keys", "pointer"))
    pages._auto_switch(box, registry, "Use new MIDI devices", ("midi.in",))
    return box
