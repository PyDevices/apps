# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What Files does to the filesystem, with no screen: list, rename, delete, make a folder.

Paths use ``/`` everywhere, as `appkit.places` does, and `appkit.places.shown`
turns one into what a person on this device would type.
"""

import os
import time

from appkit import net, places, userfolders

DIR_MODE = 0x4000  # S_IFDIR, in os.stat's mode on every interpreter
#: Characters a file or folder name can't have, on any filesystem a board or a computer uses.
BAD = '/\\:*?"<>|'
#: Where a name ends that a person would see as its type: ``song.mp3`` -> ``.mp3``.
NO_EXT = ""


class Place:
    """One of the top-level places Files lists: its name and its folder."""

    def __init__(self, label, path, write=False):
        self.label = label
        self.path = path
        #: Whether writing here needs the shared mount made writable (`places.hold`).
        self.write = write

    def __repr__(self):
        return "Place(%r, %r)" % (self.label, self.path)


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_dir(path):
    """Whether *path* is a folder."""
    try:
        return bool(os.stat(path)[0] & DIR_MODE)
    except OSError:
        return False


def roots():
    """The places to start from, in the order Files lists them.

    On a board: flash, then the SD card and a USB flash drive while each is
    mounted. On a computer: Documents/OmniPython, made if it's missing, then
    the Music and Pictures folders apps use. In a browser page: its own
    filesystem.
    """
    where = places.host()
    if where == "browser":
        return [Place("Files", "/")]
    if where == "board":
        out = [Place("Flash", places.flash_root() or "/")]
        if _exists(places.SD):
            out.append(Place("SD card", places.SD, True))
        if _exists(places.DRIVE):
            out.append(Place("USB drive", places.DRIVE, True))
        return out
    out = []
    try:
        docs = userfolders.folder("documents") + "/OmniPython"
        _makedirs(docs)
        out.append(Place("OmniPython", docs))
    except OSError:
        pass
    for label, kind in (("Music", "music"), ("Pictures", "photos")):
        try:
            folder = places.home_folder(kind)
        except OSError:
            continue
        if is_dir(folder):
            out.append(Place(label, folder))
    return out


def _makedirs(path):
    if is_dir(path):
        return
    parent = path.rsplit("/", 1)[0]
    if parent and parent != path:
        _makedirs(parent)
    os.mkdir(path)


def place_of(path, where):
    """The `Place` in *where* that *path* is in, the deepest when they nest; None outside them all."""
    best = None
    for p in where:
        root = p.path.rstrip("/")
        if path == p.path or root == "" or path == root or path.startswith(root + "/"):
            if best is None or len(p.path) > len(best.path):
                best = p
    return best


def join(folder, name):
    """*name* in *folder*: ``/`` + ``main.py`` is ``/main.py``."""
    return folder.rstrip("/") + "/" + name if folder != "/" else "/" + name


def parent(path):
    """The folder *path* is in."""
    head = path.rstrip("/").rsplit("/", 1)[0]
    return head or "/"


def base(path):
    """The last part of *path*."""
    return path.rstrip("/").rsplit("/", 1)[-1]


def ext(path):
    """*path*'s type as a lowercase ending with the dot, ``.mp3``; ``""`` for none."""
    name = base(path)
    i = name.rfind(".")
    return name[i:].lower() if i > 0 else NO_EXT


class Entry:
    """A file or folder in a listing."""

    def __init__(self, name, path, folder, size):
        self.name = name
        self.path = path
        self.folder = folder
        self.size = size

    def __repr__(self):
        return "Entry(%r, %s)" % (self.name, "folder" if self.folder else self.size)


def listing(folder, hidden=False, skip=()):
    """The folders in *folder*, then its files, each in name order ignoring case.

    Args:
        folder: the folder to list.
        hidden: list names that start with a dot too.
        skip: full paths to leave out (the card's and drive's mount points,
            in flash's own listing, where they're places of their own).

    Raises:
        OSError: the folder can't be read.
    """
    folders = []
    files = []
    for name in os.listdir(folder):
        if not hidden and name.startswith("."):
            continue
        path = join(folder, name)
        if path in skip:
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        if st[0] & DIR_MODE:
            folders.append(Entry(name, path, True, 0))
        else:
            files.append(Entry(name, path, False, st[6]))
    folders.sort(key=lambda e: e.name.lower())
    files.sort(key=lambda e: e.name.lower())
    return folders + files


def check_name(name):
    """*name*, trimmed, when a file or folder can be called that.

    Raises:
        ValueError: it's empty, ``.`` or ``..``, or has a character a
            filesystem won't take, saying which.
    """
    name = name.strip()
    if not name or name in (".", ".."):
        raise ValueError("Give it a name.")
    for ch in name:
        if ch in BAD or ord(ch) < 32:
            raise ValueError("A name can't have %s in it." % (repr(ch) if ord(ch) < 32 else ch))
    return name


def rename(path, name):
    """Rename *path* to *name*, in the same folder. Returns the new path.

    Raises:
        ValueError: *name* isn't a name (`check_name`), or something there
            has it already.
        OSError: the filesystem refused.
    """
    name = check_name(name)
    new = join(parent(path), name)
    if new == path:
        return path
    if _exists(new):
        raise ValueError("%s is there already." % name)
    os.rename(path, new)
    return new


def make_folder(folder, name):
    """Make a folder called *name* in *folder*. Returns its path.

    Raises:
        ValueError: *name* isn't a name, or something there has it already.
        OSError: the filesystem refused.
    """
    name = check_name(name)
    path = join(folder, name)
    if _exists(path):
        raise ValueError("%s is there already." % name)
    os.mkdir(path)
    return path


def count(path):
    """``(files, folders)`` inside folder *path*, at every depth."""
    files = folders = 0
    for e in listing(path, hidden=True):
        if e.folder:
            f, d = count(e.path)
            files += f
            folders += d + 1
        else:
            files += 1
    return files, folders


def delete(path):
    """Delete file *path*, or folder *path* and everything in it.

    Raises:
        OSError: the filesystem refused; what was deleted before stays deleted.
    """
    if is_dir(path):
        for e in listing(path, hidden=True):
            delete(e.path)
        os.rmdir(path)
    else:
        os.remove(path)


def size_text(n):
    """*n* bytes as a person reads it: ``512 bytes``, ``4.2 KB``, ``3.1 MB``."""
    if n < 1024:
        return "%d byte%s" % (n, "" if n == 1 else "s")
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return ("%.1f %s" if n < 100 else "%d %s") % (n, unit)
    return "%d GB" % n


def zone():
    """Seconds the local clock (`appkit.net.local_time`, what the status bar
    shows) is ahead of ``time.localtime``, to the minute: a board's zone once
    a library has found it, and 0 on a computer, whose clock is local already."""
    return int(round((time.mktime(net.local_time()) - time.mktime(time.localtime())) / 60)) * 60


def _when(t):
    try:
        lt = time.localtime(t + zone())
    except (OverflowError, OSError, ValueError):
        return None
    return "%04d-%02d-%02d %02d:%02d" % lt[:5]


def info(path):
    """What Info shows about *path*: ``[(what, text), ...]``.

    The size (for a folder, what's in it), when it last changed, and where it is.
    """
    st = os.stat(path)
    rows = []
    if st[0] & DIR_MODE:
        files, folders = count(path)
        rows.append(("Holds", "%d file%s, %d folder%s" % (files, "" if files == 1 else "s", folders, "" if folders == 1 else "s")))
    else:
        rows.append(("Size", size_text(st[6])))
    when = _when(st[8])
    if when is not None and st[8] > 0:
        rows.append(("Changed", when))
    rows.append(("Where", places.shown(parent(path))))
    return rows


def openers(path, info):
    """The apps that open *path*'s type: ``[(name, title), ...]`` in title order.

    Args:
        path: the file.
        info: each app's ``app.json``, by name (a launcher's ``info``). An app
            opens the endings listed in its ``"opens"``, such as ``[".mp3"]``.
    """
    e = ext(path)
    if not e:
        return []
    found = []
    for name, app in info.items():
        if e in [x.lower() for x in app.get("opens", ())]:
            found.append((name, app.get("title", name)))
    found.sort(key=lambda a: a[1].lower())
    return found
