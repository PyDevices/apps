# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show a spectrum analyzer dancing to music that needs no audio.

Puts a Spectrum meter on the bottom half of the display and feeds it from
FakeMusic, a source of band levels that moves like a band playing. The bars
rise and fall with the kick, snare and hats, and the meter prints its frame
rate every five seconds.

Needs: a board_config with a display_drv, which an OmniPython board
package or omnipython-desktop provides, and pygraphics. The same meter takes real
sound on a board whose firmware has audiodsp's audio pump and audioanalysis.

Run it:

    micropython spectrum_simpletest.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

import board_config
import appdev
from spectrum.analyzer import Spectrum
from spectrum.fake_music import FakeMusic

# Change these to match your setup.
FRAME_MS = 16  # how often the bars move
STYLE = "smooth"  # or "segmented"

# The app runs the timer that draws each frame.
app = appdev.App(board_config)
display = app.primary

# Build the meter on the fake music. It makes one FakeMusic for the number
# of bars that fit the display's width.
meter = Spectrum(display, FakeMusic, style=STYLE, report=True)
print("spectrum: %d bands, %d x %d at row %d" % (meter.view.bands, meter.view.width, meter.view.height, meter.y))

# Start drawing. It runs until you close the window.
meter.start(app, period_ms=FRAME_MS)
