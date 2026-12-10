# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open the app with no window and save a picture of every page.

    python screens.py OUT_DIR [WIDTH HEIGHT]
    micropython screens.py OUT_DIR [WIDTH HEIGHT]

Run it from outside the folder, with fmsynth's folder and applibs.ui.controls on the
path. Each page is written to OUT_DIR as ``<page>-<width>x<height>.raw``
(a ``width height`` line, then RGB565); ``raw_to_png.py`` turns those into
PNGs. Prints a line per page and ``RESULT OK``.

On a screen smaller than ``fmsynth.SCREEN`` the app must refuse: it opens no
panel and says what it needs. Then the script saves that as
``refused-<width>x<height>.raw``, prints ``page refused`` and ``RESULT OK``,
or ``RESULT FAIL`` when the panel opened anyway.
"""

import sys

import _headless

out_dir = sys.argv[1]
WIDTH = int(sys.argv[2]) if len(sys.argv) > 2 else 800
HEIGHT = int(sys.argv[3]) if len(sys.argv) > 3 else 480
_headless.display(WIDTH, HEIGHT)

import fmsynth  # noqa: E402

scope = _headless.Scope(WIDTH, HEIGHT)
app = fmsynth.main(scope)
scope.run(10)
if WIDTH < fmsynth.SCREEN[0] or HEIGHT < fmsynth.SCREEN[1]:
    _headless.save_raw("%s/refused-%dx%d.raw" % (out_dir, WIDTH, HEIGHT))
    print("page refused")
    print("RESULT OK" if app is None else "RESULT FAIL: the panel opened on a %d x %d screen" % (WIDTH, HEIGHT))
    sys.exit(0 if app is None else 1)
panel = app.panel
editor = app.editor


def shot(name):
    scope.run(3)
    path = "%s/%s-%dx%d.raw" % (out_dir, name, WIDTH, HEIGHT)
    _headless.save_raw(path)
    print("page", name, "display:", repr(panel.display.text(0)), repr(panel.display.text(1)))


# The bank, with a voice chosen from MIDI.
app.program(8)
shot("bank")
panel.show("algo")
shot("algo")
# A carrier, then a modulator with a fixed frequency, each with a stage lit.
panel.show("op1")
panel._focused(panel._page_knobs["op"][1].enc)
panel._show_idle()
shot("op1")
for number in (2, 3, 4, 5):
    panel.show("op%d" % number)
    shot("op%d" % number)
panel.show("op6")
editor.set_op(6, "fixed", 1)
panel.sync()
shot("op6-fixed")
editor.select(editor.slot)
panel.show("global")
shot("global")
# An edit shows on the display and lights COMPARE.
panel.show("op2")
knob = panel._page_knobs["op"][8]
knob.enc._change(40)
shot("op2-edited")
# The header at work: a note on channel 5 just arrived, the meter is up and
# the load has been read. Then the pads the MIDI button opens.
app.set_channel(5)
panel.show("algo")
scope.run(3)
panel.set_meter(0.8)
panel.set_midi_light(True)
panel.set_status("LOAD 12% U0")
_headless.save_raw("%s/%s-%dx%d.raw" % (out_dir, "algo-playing", WIDTH, HEIGHT))
print("page algo-playing header:", repr(panel.subtitle.get_text()), panel.meter.level)
panel.set_midi_light(False)
panel.open_channels()
shot("channels")
scope.close()
print("RESULT OK")
