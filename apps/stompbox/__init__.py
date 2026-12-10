# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Stompbox: play a guitar or a WAV clip through a board of up to four pedals.

Each pedal is an audioeffects effect, drawn in a style of its own, with its
knobs and patches on screen. Live takes the board's input, a capture device
on Windows, or the browser's. The clips are where `applibs.app.places` keeps
``guitar-clips``: Music/guitar-clips on a computer (or ``$STOMPBOX_CLIPS``),
and on a board ``/usb/guitar-clips``, ``/sd/guitar-clips``,
``/guitar-clips`` and ``/data/guitar-clips``. It needs
audioeffects, and a firmware or interpreter with audiodsp.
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
