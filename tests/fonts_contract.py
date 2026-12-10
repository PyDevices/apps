# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that applibs.ui.controls's now-playing labels draw accented letters, in one interpreter.

    python tests/fonts_contract.py   (from tests/, with lib/ on the path)

Each of nowplaying's fonts goes on a label made by ``nowplaying.label``. The
label has to get a font with Latin-1's letters in front of the built-in
Montserrat, at the built-in font's line height, and draw "É" differently from
"E" and from the placeholder for a letter it lacks. A size has to load only
when a label first uses it, and be freed once every label using it is gone.
Prints PASS or FAIL per check, then ALL PASSED.
"""

import sys

sys.path.insert(0, "../lib")  # ahead of tests/, whose applibs.app folder would hide the real one

import lvgl as lv  # noqa: E402

import _headless  # noqa: E402

W, H = 120, 60
frame = _headless.display(W, H)

from applibs.ui.controls import fonts
from applibs.media import nowplaying  # noqa: E402

failures = []


def check(name, ok, why=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL %s: %s" % (name, why))
        failures.append(name)


def drawn(font, text):
    """The frame after drawing *text* alone in a `nowplaying.label` of *font*."""
    scr = lv.screen_active()
    scr.clean()
    lbl = nowplaying.label(scr, font, 0xFFFFFF)
    lbl.set_text(text)
    lbl.set_pos(4, 4)
    _headless.refresh()
    return bytes(frame), lbl


check("nothing is loaded before a label asks", fonts.loaded() == [], fonts.loaded())

NAMES = ("F_HUGE", "F_TITLE", "F_BIG", "F_MID", "F_BODY", "F_SMALL", "F_TINY")
for name in NAMES:
    base = getattr(nowplaying, name)
    plain_e, lbl = drawn(base, "E")
    missing, lbl = drawn(base, "Ж")  # in neither font, so LVGL draws its placeholder
    accent_e, lbl = drawn(base, "É")
    font = lbl.get_style_text_font(0)
    check("%s: the label's font has the accented letters" % name, font is not base and font.fallback is not None)
    check("%s: same line height as the built-in font" % name, font.get_line_height() == base.get_line_height(),
          "%d, built-in %d" % (font.get_line_height(), base.get_line_height()))
    check("%s: draws E-acute, not E or a placeholder" % name, accent_e != plain_e and accent_e != missing)

sizes = fonts.loaded()
check("only nowplaying's sizes are loaded", set(sizes) <= set(fonts.SIZES) and sizes, sizes)

lv.screen_active().clean()
_headless.advance(10)
check("deleting the last label frees its font", fonts.loaded() == [], fonts.loaded())

try:
    fonts.use(lv.label(lv.screen_active()), 13)
    check("a size with no font fails loudly", False, "no error")
except ValueError:
    check("a size with no font fails loudly", True)

if failures:
    print("FAILED: %d" % len(failures))
    sys.exit(1)
print("ALL PASSED")
