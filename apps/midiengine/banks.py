# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Which SoundFonts the midiEngine can play: ``$SOUNDFONT`` alone when it
is set, else every ``.sf2`` in the folders `applibs.app.places` keeps
``soundfonts`` in, each folder's in name order: Documents/OmniPython/soundfonts
on a computer; on a board ``/usb/soundfonts`` and ``/sd/soundfonts`` (the
drive and card, mounted while the app is open), then ``/soundfonts`` on
flash, then ``/data/soundfonts``. With more than one, the app asks which.

No LVGL here, so the contract runs it on CPython and MicroPython alike.
"""

import os
import sys

#: A computer rather than a board: CPython, or MicroPython on a desktop
#: operating system (micropython.exe, the unix port); applibs.app.data's test.
DESKTOP = sys.implementation.name == "cpython" or sys.platform in (
    "linux", "darwin", "win32", "cygwin", "freebsd", "openbsd", "netbsd")
SOUNDFONTS = "soundfonts"  # the kind of file, for applibs.app.places


def getenv(name):
    fn = getattr(os, "getenv", None)
    return fn(name) if fn is not None else None


def folders():
    """Where to look, in order."""
    # Imported here, not at the top: the contract runs candidates() without applibs.app.
    from applibs.app import places

    return places.folders(SOUNDFONTS)


def where_text():
    """Where to put a SoundFont, for a message."""
    from applibs.app import places

    return places.where_text(SOUNDFONTS)


def size_of(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return None


def candidates(where, env=None):
    """``[(path, bytes)]``: ``[env]`` alone when it is set (asked for by
    name, so never a choice), else every ``.sf2`` in the folders *where*.
    A folder that isn't there is skipped; bytes is None when the file
    can't be read."""
    if env:
        return [(env, size_of(env))]
    found = []
    for folder in where:
        try:
            names = sorted(n for n in os.listdir(folder) if n.lower().endswith(".sf2"))
        except OSError:
            continue
        for n in names:
            path = folder + "/" + n
            found.append((path, size_of(path)))
    return found


def name_of(path):
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def mb_text(size):
    if size is None:
        return "?"
    return "%.1f MB" % (size / 1048576)
