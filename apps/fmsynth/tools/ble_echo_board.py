# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Echo each note fmsynth plays back over the board's chosen MIDI out, board side.

A bench aid for timing, not part of the app. With fmsynth open in Home and
"Paired device over Bluetooth" chosen for MIDI in and MIDI out in
Connections, from a held REPL (``mcuctl hold ask --file``):

    import ble_echo_board as e; e.on()

Every note-on then goes back over the links chosen for MIDI out once the app
has handled it, heard or ignored by channel, so ``ble_phrase.py`` on the
computer can time the round trip through the app's own input. ``e.off()``
puts the app back as it was; ``e.counts`` is the notes echoed and the
echoes that couldn't be sent.
"""Echo each note fmsynth plays back over Bluetooth MIDI, board side.

A bench aid for timing, not part of the app. With fmsynth open in Home and
its Bluetooth on, from a held REPL (``mcuctl hold ask --file``):

    import ble_echo_board as e; e.on()

Every note-on then goes back to whatever is connected once the app has
handled it, heard or ignored by channel, so ``ble_phrase.py`` on the
computer can time the round trip through the app's own input. ``e.off()``
puts the app back as it was; ``e.counts`` is the notes echoed and the
echoes that couldn't be sent.
"""

import sys

from midiports import endpoints

counts = [0, 0]
_was = []


def _app():
    module = sys.modules.get("apps.fmsynth.app") or sys.modules["fmsynth.app"]
    return module.current


def on():
    app = _app()
    if _was:
        return
    played = app.note_on
    _was.append(played)
    message = bytearray(3)
    link = endpoints.fan_out()

    def note_on(note, velocity, channel=0):
        played(note, velocity, channel)
        message[0] = 0x90 | channel
        message[1] = note
        message[2] = velocity
        try:
            link.write(message)
            counts[0] += 1
        except Exception:  # nothing connected
            counts[1] += 1

    app.note_on = note_on


def off():
    if _was:
        del _app().note_on  # the instance's stand-in goes; the class's method is back
        del _was[:]
