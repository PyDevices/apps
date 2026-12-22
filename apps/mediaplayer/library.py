# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find local tracks, pictures and cover art in the device's media folders."""

import os

from applibs.app import openwith, places

AUDIO = (".mp3", ".wav", ".ogg")
JPEG = (".jpg", ".jpeg")
IMAGES = JPEG + (".png", ".webp", ".bmp")


def title(path):
    name = path.rsplit("/", 1)[-1]
    ending = openwith.ending(name)
    return name[:-len(ending)] if ending else name


def regular_file(path):
    try:
        return os.stat(path)[0] & 0xF000 == 0x8000
    except OSError:
        return False


def listing(folder, endings):
    """Media files in one folder, in case-insensitive name order."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    prefix = folder.rstrip("/") + "/"
    return [prefix + n for n in sorted(names, key=lambda n: (n.lower(), n))
            if openwith.ending(n) in endings and regular_file(prefix + n)]


def collection(kind, endings, opened=None):
    """Files in the library, or the neighbors of a file opened from Files."""
    if opened is not None:
        folder = opened.rsplit("/", 1)[0] or "/"
        if len(folder) == 2 and folder[1] == ":":
            folder += "/"
        # Keep the handed-off path even when unreadable, so opening it reports its own error.
        paths = listing(folder, endings)
        if opened not in paths:
            paths.insert(0, opened)
        return paths, places.shown(folder)
    if places.host() == "computer":
        folder = places.home_folder(kind)
        return listing(folder, endings), places.shown(folder)
    found = []
    for folder in places.folders(kind):
        found.extend(listing(folder, endings))
    return found, places.where_text(kind)


def cover(path, endings):
    """A matching image beside a track, or the cover shared by its folder."""
    folder = path.rsplit("/", 1)[0]
    stem = path[:-len(openwith.ending(path))]
    for base in (stem, folder + "/cover", folder + "/folder"):
        for extension in endings:
            candidate = base + extension
            if regular_file(candidate):
                return candidate
    return None
