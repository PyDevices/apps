# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app for the surfaces' checks that follows MIDI in and reads it, as
Synth Station does: the inputs chosen, read as one port, opened again each
time the choice moves, and pinned with Synth Station's pin so the board's
synth leaves them to it."""

from apps.synthstation.midi import Pin
from midiports import endpoints

from . import seen


def main(scope):
    seen["listener"] = scope
    seen["heard"] = bytearray()
    port = [None]
    buf = bytearray(64)

    def reopen(eps=None):
        if port[0] is not None:
            port[0].close()
        port[0] = endpoints.merged_in()
        seen["inputs"] = [ep.id for ep in (eps or [])]

    def read(_t=None):
        n = port[0].readinto(buf) if port[0] is not None else None
        if n:
            seen["heard"].extend(buf[:n])

    pin = Pin()
    scope.on_close(pin.close)
    reopen(scope.follow("midi.in", reopen))
    scope.every(10, read)
