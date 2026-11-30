# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Turn the ``.raw`` frames screens.py writes into PNGs (needs Pillow).

    python raw_to_png.py RAW_DIR PNG_DIR
"""

import os
import sys

from PIL import Image

raw_dir, png_dir = sys.argv[1], sys.argv[2]
os.makedirs(png_dir, exist_ok=True)
for name in sorted(os.listdir(raw_dir)):
    if not name.endswith(".raw"):
        continue
    with open(os.path.join(raw_dir, name), "rb") as f:
        width, height = (int(n) for n in f.readline().split())
        data = f.read()
    image = Image.frombytes("RGB", (width, height), data, "raw", "BGR;16")
    image.save(os.path.join(png_dir, name[:-4] + ".png"))
    print(name[:-4] + ".png")
