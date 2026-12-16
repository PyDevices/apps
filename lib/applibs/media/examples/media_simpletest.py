# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""List the titles you can cast to a TV.

Checks the file extensions and prints the titles a receiver would show.
You should see Blue in Green and Sunset. The text file is skipped.

Needs: applibs.media and its dependencies, including LVGL. You can use
the sample paths without the files or a TV.

Run it:

    micropython media_simpletest.py

Tested on: unix MicroPython 1.30.0-preview.395.gced2dfa37c,
unix CircuitPython 11.0.0 and CPython 3.12.3 on Linux.
"""

from applibs.media.castmedia import title_of
from applibs.media.castto import castable

# Only offer files the Cast to action recognises.
for path in ("/music/Blue in Green.mp3", "/photos/Sunset.jpg", "/notes.txt"):
    if castable(path):
        print(title_of(path))
