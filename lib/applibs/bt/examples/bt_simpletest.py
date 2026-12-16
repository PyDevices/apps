# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check how the Bluetooth receiver names an incoming file.

A phone sends a photo name with a folder and a time. The receiver drops
the folder and replaces the colon so a FAT card can store the photo.
You should see 12_30.jpg.

Needs: applibs.bt and its dependencies. No radio or card is needed.

Run it:

    micropython bt_simpletest.py

Tested on: unix MicroPython 1.30.0-preview.395.gced2dfa37c,
unix CircuitPython 11.0.0 and CPython 3.12.3 on Linux.
"""

from applibs.bt.btfiles import safe_name

# Use the name a phone might send without transferring a file.
print(safe_name("Photos/12:30.jpg"))
