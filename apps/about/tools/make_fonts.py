# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Make the fonts About draws accented letters with, one for each size LVGL builds Montserrat in.

    python apps/about/tools/make_fonts.py PATH/TO/Montserrat-Medium.ttf

LVGL's own Montserrat stops at ASCII. Each file here holds the rest of
Latin-1 (U+00A0 to U+00FF) and the quotes and dashes licences use, made from
the same Montserrat Medium with lv_font_conv, so About can draw a name like
Zoltán Vörös. About loads the file for the size it draws at and falls back to
the built-in font for ASCII. LVGL keeps the TTF in its repository at
scripts/generators/built_in_font/Montserrat-Medium.ttf. Needs lv_font_conv
(``npm install -g lv_font_conv``).
"""

import os
import subprocess
import sys

SIZES = (14, 16, 24, 32, 40)
RANGES = ("0xA0-0xFF", "0x2013-0x2014,0x2018-0x2019,0x201C-0x201D,0x2022,0x2026,0x20AC")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")


def main(ttf):
    for size in SIZES:
        out = os.path.join(OUT, "latin1_%d.bin" % size)
        # LVGL's loader takes a compressed file, then draws its glyphs blank.
        cmd = ["lv_font_conv", "--font", ttf, "--size", str(size), "--bpp", "4", "--no-compress", "--format", "bin", "-o", out]
        for r in RANGES:
            cmd += ["-r", r]
        subprocess.run(cmd, check=True)
        print(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
