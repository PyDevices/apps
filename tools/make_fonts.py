# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Make the fonts applibs.ui.controls draws accented letters with, one for each size LVGL builds Montserrat in.

    python tools/make_fonts.py PATH/TO/Montserrat-Medium.ttf

LVGL's own Montserrat stops at ASCII. Each module this writes in
lib/applibs/ui/controls/fonts holds the rest of Latin-1 (U+00A0 to U+00FF) and the
quotes, dashes, bullet, ellipsis and euro sign that names and licences use,
made from the same Montserrat Medium with lv_font_conv, as LVGL's binary font
format in a bytes constant. A module, not a .bin file, because a library
installs only Python on a board, and a frozen bytes constant stays in flash.
`applibs.ui.controls.fonts` loads one when a label first draws at its size and hands
ASCII to the built-in font. LVGL keeps the TTF in its repository at
scripts/generators/built_in_font/Montserrat-Medium.ttf. Needs lv_font_conv
(``npm install -g lv_font_conv``).
"""

import os
import subprocess
import sys
import tempfile

#: The Montserrat sizes LVGL builds here (lv_conf.h); applibs.ui.controls.fonts.SIZES must match.
SIZES = (14, 16, 24, 32, 40)
RANGES = ("0xA0-0xFF", "0x2013-0x2014,0x2018-0x2019,0x201C-0x201D,0x2022,0x2026,0x20AC")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "applibs", "ui", "controls", "fonts")
WIDTH = 96  # characters of bytes literal on a line

HEADER = '''# SPDX-FileCopyrightText: 2011 The Montserrat Project Authors
#
# SPDX-License-Identifier: OFL-1.1
"""Montserrat Medium at %d px: the Latin-1 letters past ASCII, in LVGL's binary font format.

Made by tools/make_fonts.py with lv_font_conv; run that again rather than editing this.
The licence is in OFL.txt beside this file.
"""

DATA = (
'''

STUB = '''# SPDX-FileCopyrightText: 2011 The Montserrat Project Authors
#
# SPDX-License-Identifier: OFL-1.1
"""Montserrat Medium at %d px: the Latin-1 letters past ASCII, in LVGL's binary font format."""

DATA: bytes
'''


def _escape(byte):
    if byte in (0x22, 0x5C) or not 0x20 <= byte < 0x7F:
        return "\\x%02x" % byte
    return chr(byte)


def render(size, data):
    """The text of the module for *size* px, holding *data*."""
    lines = []
    line = ""
    for byte in data:
        piece = _escape(byte)
        if len(line) + len(piece) > WIDTH:
            lines.append('    b"%s"\n' % line)
            line = ""
        line += piece
    if line:
        lines.append('    b"%s"\n' % line)
    return HEADER % size + "".join(lines) + ")\n"


def convert(ttf, size):
    """The lv_font_conv binary font of *ttf*'s Latin-1 letters at *size* px."""
    with tempfile.TemporaryDirectory() as scratch:
        out = os.path.join(scratch, "font.bin")
        # LVGL's loader takes a compressed file, then draws its glyphs blank.
        cmd = ["lv_font_conv", "--font", ttf, "--size", str(size), "--bpp", "4", "--no-compress", "--format", "bin", "-o", out]
        for r in RANGES:
            cmd += ["-r", r]
        subprocess.run(cmd, check=True)
        with open(out, "rb") as f:
            return f.read()


def main(ttf):
    for size in SIZES:
        out = os.path.join(OUT, "latin1_%d.py" % size)
        with open(out, "w", encoding="utf-8") as f:
            f.write(render(size, convert(ttf, size)))
        with open(out + "i", "w", encoding="utf-8") as f:
            f.write(STUB % size)
        print(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
