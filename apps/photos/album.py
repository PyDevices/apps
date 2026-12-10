# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The pictures Photos shows: a phone's or a camera's over USB, or the ones
on the board, and reading one a piece at a time.

An album lists its pictures newest first and reads any part of one, so the
app can fetch a big photo over a few dozen timer ticks and keep the screen
drawing. Nothing here draws, so it runs without LVGL.
"""

import os

try:
    from usbdev.host import mtp
except ImportError:  # no USB host package here: only the board's own pictures
    mtp = None

#: How much of a picture one step reads, in bytes.
CHUNK = 65536
#: The endings of the pictures Photos opens when it's handed a file (its
#: ``app.json`` says the same in ``"opens"``).
OPENS = (".jpg", ".jpeg")
#: PTP's answer when a device can't narrow a listing by format.
_BY_FORMAT_UNSUPPORTED = 0x2014


def orientation(head):
    """The EXIF orientation in the first bytes *head* of a JPEG: 1 when it
    has none, 3 when it's upside down, 6 and 8 when it's on its side."""
    if len(head) < 4 or head[0] != 0xFF or head[1] != 0xD8:
        return 1
    i = 2
    while i + 4 <= len(head) and head[i] == 0xFF:
        marker = head[i + 1]
        length = head[i + 2] << 8 | head[i + 3]
        if marker == 0xE1 and bytes(head[i + 4 : i + 10]) == b"Exif\x00\x00":
            return _tiff_orientation(head, i + 10, i + 2 + length)
        if marker == 0xDA:  # the picture starts: no EXIF before it
            return 1
        i += 2 + length
    return 1


def _tiff_orientation(b, base, end):
    if base + 8 > min(end, len(b)):
        return 1
    big = b[base] == 0x4D  # "MM"

    def u16(p):
        return b[p] << 8 | b[p + 1] if big else b[p + 1] << 8 | b[p]

    def u32(p):
        return u16(p) << 16 | u16(p + 2) if big else u16(p + 2) << 16 | u16(p)

    ifd = base + u32(base + 4)
    if ifd + 2 > len(b):
        return 1
    for k in range(u16(ifd)):
        p = ifd + 2 + 12 * k
        if p + 12 > len(b):
            break
        if u16(p) == 0x0112:
            value = u16(p + 8)
            return value if 1 <= value <= 8 else 1
    return 1


class PhoneAlbum:
    """The photos in DCIM on a phone or a camera, over `usbdev.host.mtp`.

    Args:
        phone: the open ``usbdev.host.mtp.MTP``.
        name (str): what the device is called, for the status line.

    `list` raises ``usbdev.host.mtp.NoStorageError`` while a phone is locked
    or hasn't been allowed to share its files.
    """

    def __init__(self, phone, name):
        self.phone = phone
        self.name = name
        self._format = {}
        self._info = {}

    def list(self):
        """The pictures' handles, newest first."""
        p = self.phone
        dcim = p.find("DCIM")
        if dcim is None:
            return []
        folders = [dcim]
        for h in p.handles(parent=dcim):
            if self.info(h).is_folder:
                folders.append(h)
        self._format = {}
        for folder in folders:
            for fmt in (mtp.JPEG, mtp.HEIF):
                try:
                    found = p.handles(format=fmt, parent=folder)
                except mtp.NoStorageError:
                    raise
                except mtp.MTPError as e:
                    if e.code != _BY_FORMAT_UNSUPPORTED:
                        raise
                    found = None
                if found is None:  # a camera that lists only everything at once
                    for h in p.handles(parent=folder):
                        f = self.info(h).format
                        if f in (mtp.JPEG, mtp.HEIF):
                            self._format[h] = f
                    break
                for h in found:
                    self._format[h] = fmt
        # Each new object gets a higher handle, so the highest is the newest.
        return sorted(self._format, reverse=True)

    def info(self, item):
        got = self._info.get(item)
        if got is None:
            got = self._info[item] = self.phone.info(item)
        return got

    def title(self, item):
        return self.info(item).name

    def size(self, item):
        return self.info(item).size

    def jpeg(self, item):
        """Whether the picture itself is a JPEG; a HEIF photo shows its thumbnail."""
        return self._format.get(item, mtp.JPEG) == mtp.JPEG

    def thumb(self, item):
        """The device's small JPEG of the picture, or None when it has none."""
        try:
            data = self.phone.thumb(item)
        except OSError:
            return None
        return data or None

    def read(self, item, offset, n):
        return self.phone.read_part(item, offset, n)

    def close(self):
        self.phone.close()


class FolderAlbum:
    """Pictures in files: what the camera apps saved on the board.

    Args:
        photos (list): ``[(key, path)]``, newest first, as
            ``applibs.media.cam.photos`` gives them.
        name (str): what to call them on the status line.
    """

    def __init__(self, photos, name):
        self.photos = photos
        self.name = name

    def list(self):
        return [path for _key, path in self.photos]

    def title(self, item):
        return item.rsplit("/", 1)[-1]

    def size(self, item):
        return os.stat(item)[6]

    def jpeg(self, item):
        return True

    def thumb(self, item):
        return None

    def read(self, item, offset, n):
        with open(item, "rb") as f:
            f.seek(offset)
            return f.read(n)

    def close(self):
        pass


def opens(path):
    """Whether *path* is a picture Photos opens: one of `OPENS`."""
    low = path.lower()
    return any(low.endswith(e) for e in OPENS)


def pictures_at(path):
    """The pictures in *path*'s folder, in name order, and where *path* is among them.

    Returns:
        ``(album, i)``: a `FolderAlbum` of every picture there that `opens`,
        called by the folder's name, and *path*'s index (0 when it isn't
        one of them).
    """
    folder = path.rsplit("/", 1)[0] if "/" in path else "."
    try:
        names = sorted(os.listdir(folder or "/"))
    except OSError:
        names = []
    items = [folder + "/" + n for n in names if opens(n)]
    i = items.index(path) if path in items else 0
    return FolderAlbum([(item, item) for item in items], folder.rsplit("/", 1)[-1] or "/"), i


class Fetch:
    """One picture from *album*, read *chunk* bytes per `step`."""

    def __init__(self, album, item, chunk=CHUNK):
        self.album = album
        self.item = item
        self.chunk = chunk
        self.size = album.size(item)
        self.data = bytearray(self.size)
        self.got = 0

    def step(self):
        """Read the next piece. True once the whole picture is in `data`."""
        n = min(self.chunk, self.size - self.got)
        if n > 0:
            part = self.album.read(self.item, self.got, n)
            if not part:
                raise OSError("%s ended after %d of %d bytes" % (self.album.title(self.item), self.got, self.size))
            self.data[self.got : self.got + len(part)] = part
            self.got += len(part)
        return self.got >= self.size
