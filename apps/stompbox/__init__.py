# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Stompbox: one effect, drawn as a pedal, with your live input through it.

Pick an effect from the guitar set (or all of audioeffects), turn its knobs,
choose a patch, and tap the footswitch to take it out of the signal path. Live
takes the board's input, a capture device on Windows, or the browser's
microphone. It needs audioeffects, and a firmware or interpreter with audiodsp.
"""

SAMPLE_RATE = 48000
CHANNELS = 2
BLOCK_FRAMES = 256


def main(scope):
    from applibs.ui import look as ui

    try:
        import audioeffects  # noqa: F401
    except ImportError as e:
        ui.missing(scope, "missing: audioeffects",
                   "Stompbox needs audioeffects and audiodsp: %s" % e)
        return
    from . import app

    app.start(scope)
