# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the person's own folders on a computer, where the operating system keeps them.

`folder` answers for ``"music"``, ``"pictures"``, ``"videos"`` and
``"documents"``:

==========  ===============================================================
Windows     the known folder (``FOLDERID_Music`` and the rest), so a folder
            moved to another drive or into OneDrive is found where it is
Linux       ``XDG_MUSIC_DIR`` and the rest from ``user-dirs.dirs``; ``~/Music``,
            ``~/Pictures``, ``~/Videos``, ``~/Documents`` when it names none
macOS       ``~/Music``, ``~/Pictures``, ``~/Movies``, ``~/Documents``
Android     the same four folders in shared storage, ``$EXTERNAL_STORAGE``
            (``/storage/emulated/0``)
==========  ===============================================================

Paths come back with ``/`` between folders on every system, as the apps
join them; `applibs.app.places.shown` turns them back for a message on Windows.
"""

import os
import struct
import sys

NAMES = ("music", "pictures", "videos", "documents")

# Linux: the key in user-dirs.dirs, and the folder in the home folder when it
# names none.
_XDG = {"music": ("XDG_MUSIC_DIR", "Music"), "pictures": ("XDG_PICTURES_DIR", "Pictures"),
        "videos": ("XDG_VIDEOS_DIR", "Videos"), "documents": ("XDG_DOCUMENTS_DIR", "Documents")}
# macOS and Android name them alike, and call videos Movies.
_APPLE = {"music": "Music", "pictures": "Pictures", "videos": "Movies", "documents": "Documents"}
# SHGetKnownFolderPath's KF_FLAG_DONT_VERIFY: answer with where the folder is
# set to be, whether or not it's on disk yet. Without it Windows fails with
# ERROR_FILE_NOT_FOUND (0x80070002) for an account that never made, or has
# deleted, its Music folder.
_DONT_VERIFY = 0x4000
# Windows' known folder IDs.
_GUIDS = {
    "music": (0x4BD8D571, 0x6D19, 0x48D3, b"\xbe\x97\x42\x22\x20\x08\x0e\x43"),
    "pictures": (0x33E28130, 0x4E1E, 0x4676, b"\x83\x5a\x98\x39\x5c\x3b\xc3\xbb"),
    "videos": (0x18989B1D, 0x99B5, 0x455B, b"\x84\x1c\xab\x7c\x74\xe4\xdd\xfc"),
    "documents": (0xFDD39AD0, 0x238F, 0x46AF, b"\xad\xb4\x6c\x85\x48\x03\x69\xc7"),
}

_found = {}


def _getenv(name):
    getenv = getattr(os, "getenv", None)
    return (getenv(name) or None) if getenv is not None else None


def _slashes(path):
    path = path.replace("\\", "/")
    while len(path) > 1 and path.endswith("/") and not path.endswith(":/"):
        path = path[:-1]
    return path


def folder(name, platform=None, getenv=None, read_text=None):
    """Where the person's *name* folder is on this computer.

    Args:
        name: one of `NAMES`.
        platform: stands in for ``sys.platform``, to ask about another system.
        getenv: stands in for ``os.getenv``.
        read_text: stands in for reading a file whole, for ``user-dirs.dirs``;
            it raises OSError when the file isn't there.

    Returns:
        The folder, with ``/`` separators. It may not exist yet.

    Raises:
        ValueError: *name* isn't one of `NAMES`.
        OSError: Windows wouldn't say where the folder is (a folder that isn't
            on disk yet still has a path), or there's no home
            folder to start from.
    """
    if name not in NAMES:
        raise ValueError("no such user folder %r: one of %s" % (name, ", ".join(NAMES)))
    platform = platform or sys.platform
    this_host = getenv is None and read_text is None and platform == sys.platform
    if this_host and name in _found:
        return _found[name]
    getenv = getenv or _getenv
    if platform == "win32":
        path = _windows(name)
    elif platform == "android":
        path = (getenv("EXTERNAL_STORAGE") or "/storage/emulated/0") + "/" + _APPLE[name]
    else:
        home = getenv("HOME")
        if not home:
            raise OSError("no HOME, so no %s folder" % (name,))
        if platform == "darwin":
            path = home + "/" + _APPLE[name]
        else:
            path = _xdg(name, home, getenv, read_text or _read_text)
    path = _slashes(path)
    if this_host:
        _found[name] = path
    return path


def _read_text(path):
    with open(path) as f:
        return f.read()


def _xdg(name, home, getenv, read_text):
    key, plain = _XDG[name]
    config = getenv("XDG_CONFIG_HOME") or home + "/.config"
    try:
        text = read_text(config + "/user-dirs.dirs")
    except OSError:
        text = ""
    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith(key + "="):
            continue
        value = line[len(key) + 1:].strip().strip('"')
        if value.startswith("$HOME"):
            value = home + value[5:]
        value = _slashes(value)
        # A key set to the home folder itself turns the folder off.
        if value.startswith("/") and value != _slashes(home):
            return value
    return home + "/" + plain


def _windows(name):
    d1, d2, d3, d4 = _GUIDS[name]
    guid = bytearray(struct.pack("<IHH", d1, d2, d3) + d4)
    if sys.implementation.name == "cpython":
        import ctypes

        out = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.c_char_p(bytes(guid)), _DONT_VERIFY, None, ctypes.byref(out))
        try:
            if hr != 0:
                raise OSError("Windows has no %s folder (SHGetKnownFolderPath: 0x%08x)" % (name, hr & 0xFFFFFFFF))
            return out.value
        finally:
            ctypes.windll.ole32.CoTaskMemFree(out)
    # MicroPython and CircuitPython for Windows reach it through ffi.
    import ffi
    import uctypes

    wide = sys.maxsize > 2**32
    out = bytearray(8 if wide else 4)
    get = ffi.open("shell32.dll").func("i", "SHGetKnownFolderPath", "pIPp")
    free = ffi.open("ole32.dll").func("v", "CoTaskMemFree", "P")
    hr = get(guid, _DONT_VERIFY, None, out)
    ptr = struct.unpack("<Q" if wide else "<I", out)[0]
    try:
        if hr != 0:
            raise OSError("Windows has no %s folder (SHGetKnownFolderPath: 0x%08x)" % (name, hr & 0xFFFFFFFF))
        chars = []
        while True:
            pair = uctypes.bytearray_at(ptr + 2 * len(chars), 2)
            code = pair[0] | (pair[1] << 8)
            if not code:
                return "".join(chars)
            chars.append(chr(code))
    finally:
        if ptr:
            free(ptr)
