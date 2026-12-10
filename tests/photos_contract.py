# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Photos shows the pictures on a phone chosen under Storage.

    python tests/photos_contract.py   (from tests/, with lib/ and the root on the path)

The app runs on a 480 x 320 display in memory against a stand-in phone that
speaks `usbdev.host.mtp`'s calls: its DCIM folders hold JPEGs of one colour
each, a HEIF photo and a JPEG taken on its side. Each check reads the
screen: which picture shows, the line under it, what the app says. A
phone that's locked, a picture too big for memory, a phone pulled out and
letting the phone go are covered too, and choosing a phone in the picker
opens Photos where a flash drive opens nothing.

Runs on CPython and on unix MicroPython; prints ``ALL PASSED``.
``test_photos.py`` runs it on both.
"""

import os
import sys

sys.path.insert(0, "..")
sys.path.insert(0, "../lib")  # ahead of tests/, whose applibs.app folder would hide the real one

import jpegio  # noqa: E402
import lvgl as lv  # noqa: E402

import _headless  # noqa: E402

SW, SH = 480, 320
TOP = 64  # the status bar
frame = _headless.display(SW, SH)
_headless.pointer()

from applibs.media import cam
from applibs.ui import look as ui  # noqa: E402

ui.apply_theme()

from applibs.app import connections  # noqa: E402

import apps.photos as app  # noqa: E402
from apps.photos import album  # noqa: E402

failures = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        failures.append(what)


# -- pictures


def rgb565(c):
    r, g, b = c
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def jpeg(w, h, colour_at):
    px = bytearray(w * h * 2)
    for y in range(h):
        for x in range(w):
            v = rgb565(colour_at(x, y))
            px[(y * w + x) * 2] = v & 0xFF
            px[(y * w + x) * 2 + 1] = v >> 8
    return bytes(jpegio.JpegEncoder(95).encode(px, w, h))


def solid(c, w=64, h=48):
    return jpeg(w, h, lambda x, y: c)


def exif(data, value):
    """*data*, a JPEG, with an EXIF orientation of *value*."""
    tiff = b"II*\x00\x08\x00\x00\x00" + b"\x01\x00" + b"\x12\x01\x03\x00\x01\x00\x00\x00" + bytes((value, 0, 0, 0)) + b"\x00" * 4
    body = b"Exif\x00\x00" + tiff
    n = len(body) + 2
    return data[:2] + b"\xff\xe1" + bytes((n >> 8, n & 0xFF)) + body + data[2:]


RED, GREEN, BLUE, GREY = (255, 0, 0), (0, 255, 0), (0, 0, 255), (128, 128, 128)
YELLOW = (255, 255, 0)


def colour(x, y):
    v = frame[(y * SW + x) * 2] | frame[(y * SW + x) * 2 + 1] << 8
    return ((v >> 8) & 0xF8, (v >> 3) & 0xFC, (v << 3) & 0xF8)


def near(got, want):
    return all(abs(a - b) < 64 for a, b in zip(got, want))


# -- the stand-in phone

JPEG, HEIF, FOLDER = 0x3801, 0xB301, 0x3001


class MTPError(OSError):
    def __init__(self, op, code, message=None):
        super().__init__(5, message or "PTP op 0x%04x answered 0x%04x" % (op, code))
        self.op = op
        self.code = code


class NoStorageError(MTPError):
    pass


class Info:
    def __init__(self, handle, name, fmt, size, parent):
        self.handle = handle
        self.name = name
        self.format = fmt
        self.size = size
        self.parent = parent

    @property
    def is_folder(self):
        return self.format == FOLDER


class Phone:
    """DCIM/Camera and DCIM/Screenshots, as an Android phone lists them."""

    def __init__(self, files):
        self.locked = False
        self.pulled = False
        self.by_format = True
        self.closed = False
        self.reads = []
        self.objects = {1: Info(1, "DCIM", FOLDER, 0, 0), 2: Info(2, "Camera", FOLDER, 0, 1),
                        3: Info(3, "Screenshots", FOLDER, 0, 1)}
        self.data = {}
        self.thumbs = {}
        for handle, name, parent, data, thumb in files:
            fmt = HEIF if name.endswith(".heic") else JPEG
            self.objects[handle] = Info(handle, name, fmt, len(data), parent)
            self.data[handle] = data
            if thumb is not None:
                self.thumbs[handle] = thumb

    def _gone(self):
        if self.pulled:
            raise OSError(19, "no such device")

    def find(self, *path):
        parent = 0
        for name in path:
            for o in self.objects.values():
                if o.parent == parent and o.name == name:
                    parent = o.handle
                    break
            else:
                return None
        return parent

    def handles(self, storage=0xFFFFFFFF, format=0, parent=None):
        self._gone()
        if self.locked:
            raise NoStorageError(0x1007, 0x2008, "no storage shared")
        if format and not self.by_format:
            raise MTPError(0x1007, 0x2014)
        parent = 0 if parent is None else parent
        return [o.handle for o in self.objects.values() if o.parent == parent and (not format or o.format == format)]

    def info(self, handle):
        self._gone()
        return self.objects[handle]

    def thumb(self, handle):
        self._gone()
        if handle not in self.thumbs:
            raise MTPError(0x100A, 0x2009)
        return self.thumbs[handle]

    def read_part(self, handle, offset, size):
        self._gone()
        self.reads.append((handle, offset, size))
        return self.data[handle][offset : offset + size]

    def close(self):
        self.closed = True


class _Module:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


phones = []


def make_phone(dev):
    if dev.phone.pulled:
        raise OSError(19, "no such device")
    phones.append(dev.phone)
    return dev.phone


fake_mtp = _Module(JPEG=JPEG, HEIF=HEIF, MTPError=MTPError, NoStorageError=NoStorageError, MTP=make_phone)
album.mtp = fake_mtp
app.mtp = fake_mtp


class Dev:
    def __init__(self, phone):
        self.phone = phone


plugged = {}  # endpoint id -> Dev
app.endpoints = _Module(device=lambda ep: plugged.get(ep.id))
connections.shares_photos = lambda ep: ep.id in plugged and isinstance(plugged[ep.id], Dev)


class Endpoint:
    def __init__(self, id, label):
        self.id = id
        self.label = label
        self.kind = "storage"
        self.state = "connected"


# -- the app's surroundings


class _Timer:
    def __init__(self, timers, cb):
        self.timers = timers
        self.cb = cb

    def deinit(self):
        if self in self.timers:
            self.timers.remove(self)


class Scope:
    """What the shell hands an app: a root under the status bar, timers, and
    what's chosen under Storage."""

    name = "photos"

    def __init__(self, chosen):
        scr = ui.plain(lv.obj(lv.screen_active()))
        scr.set_size(SW, SH)
        self.scr = scr
        self.status = ui.label(scr, "", ui.small, ui.MUTED)
        self.root = ui.plain(lv.obj(scr))
        self.root.set_pos(0, TOP)
        self.root.set_size(SW, SH - TOP)
        self.size = (SW, SH - TOP)
        self.rect = (0, TOP, SW, SH - TOP)
        self.timers = []
        self.later = []
        self.closers = []
        self.chosen = chosen
        self.heard = None

    def every(self, ms, cb):
        t = _Timer(self.timers, cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        t = _Timer(self.later, cb)
        self.later.append(t)
        return t

    def on_close(self, fn):
        self.closers.append(fn)

    def follow(self, kind, cb):
        assert kind == "storage", kind
        self.heard = cb
        return self.chosen

    def choose(self, chosen):
        self.chosen = chosen
        self.heard(chosen)
        self.run()

    def run(self, ticks=4):
        for _ in range(ticks):
            for t in list(self.timers):
                t.cb(None)
        _headless.advance(40)
        _headless.refresh()

    def fire_later(self):
        later, self.later[:] = list(self.later), []
        for t in later:
            t.cb(None)
        self.run()

    def close(self):
        for fn in self.closers:
            fn()
        self.scr.delete()


cam.mount_sd = lambda readonly=True: None
cam.unmount_sd = lambda mounted: None
own_photos = []
cam.photos = lambda scope=None: list(own_photos)

# The picture's middle on the screen: the box sits above the button row.
MID_X, MID_Y = SW // 2, TOP + (SH - TOP) // 2 - 22


# The app's root holds the picture, what it says, Prev, Next and the line
# under the picture, in that order.
NOTE, CAPTION = 1, 4


def note(scope_):
    lbl = scope_.root.get_child(NOTE)
    return "" if lbl.has_flag(lv.obj.FLAG.HIDDEN) else lbl.get_text()


def caption(scope_):
    return scope_.root.get_child(CAPTION).get_text()


PREV, NEXT = 2, 3


def tap(scope_, which):
    a = lv.area_t()
    scope_.root.get_child(which).get_coords(a)
    x, y = (a.x1 + a.x2) // 2, (a.y1 + a.y2) // 2
    _headless.touch(x, y, True, 40)
    _headless.touch(x, y, False, 40)
    scope_.run()


def tap_next(scope_):
    tap(scope_, NEXT)


def opened(phone, ep_id="usb-storage:04e8-6860-i0", label="Galaxy S21"):
    plugged.clear()
    plugged[ep_id] = Dev(phone)
    ep = Endpoint(ep_id, label)
    s = Scope([ep])
    app.main(s)
    return s, ep


# -- the album, without the screen

check(album.orientation(exif(solid(RED), 6)) == 6, "an EXIF orientation of 6 is read")
check(album.orientation(solid(RED)) == 1, "a JPEG without EXIF is upright")
check(album.orientation(b"\x89PNG....") == 1, "something that isn't a JPEG is upright")

old, new, side = solid(RED), solid(GREEN), exif(jpeg(64, 32, lambda x, y: RED if x < 32 else BLUE), 6)
FILES = (
    (10, "IMG_0001.jpg", 2, old, solid(GREY, 16, 12)),
    (11, "IMG_0002.heic", 2, b"HEIF" * 50, solid(YELLOW, 16, 12)),
    (12, "Screenshot_1.jpg", 3, side, None),
    (13, "IMG_0003.jpg", 2, new, solid(GREY, 16, 12)),
)
phone = Phone(FILES)
a = album.PhoneAlbum(phone, "Galaxy S21")
items = a.list()
check(items == [13, 12, 11, 10], "the phone's photos are listed newest first, from every DCIM folder: %r" % (items,))
check(not a.jpeg(11) and a.jpeg(13), "a HEIF photo is known as one")
phone.by_format = False
check(a.list() == [13, 12, 11, 10], "a camera that can't list by format is listed all the same")
phone.by_format = True
phone.locked = True
try:
    a.list()
    check(False, "a locked phone says so")
except NoStorageError:
    check(True, "a locked phone says so")
phone.locked = False
f = album.Fetch(a, 13, chunk=100)
steps = 1
while not f.step():
    steps += 1
check(bytes(f.data) == new and steps == (len(new) + 99) // 100, "a picture is read a piece at a time (%d pieces)" % steps)

# -- the app on the phone

phone = Phone(FILES)
s, ep = opened(phone)
_headless.refresh()
check(s.status.get_text() == "Galaxy S21", "the status line names the phone: %r" % s.status.get_text())
check(caption(s) == "IMG_0003.jpg, 1 of 4", "the newest photo comes first: %r" % caption(s))
check(near(colour(MID_X, MID_Y), GREY), "its thumbnail shows while the photo is read: %r" % (colour(MID_X, MID_Y),))
s.run()
check(near(colour(MID_X, MID_Y), GREEN), "then the photo itself: %r" % (colour(MID_X, MID_Y),))
check(note(s) == "", "and nothing is said over it: %r" % note(s))

tap_next(s)
check(caption(s) == "Screenshot_1.jpg, 2 of 4", "Next goes to the one before: %r" % caption(s))
top, bottom = colour(MID_X, MID_Y - 40), colour(MID_X, MID_Y + 40)
check(near(top, RED) and near(bottom, BLUE), "a photo taken on its side stands up: top %r, bottom %r" % (top, bottom))

tap_next(s)
check(caption(s) == "IMG_0002.heic, 3 of 4", "a HEIF photo: %r" % caption(s))
check(near(colour(MID_X, MID_Y), YELLOW), "shows the phone's JPEG of it: %r" % (colour(MID_X, MID_Y),))
check(not [r for r in phone.reads if r[0] == 11], "and isn't read: %r" % phone.reads)

tap(s, PREV)
check(caption(s) == "Screenshot_1.jpg, 2 of 4", "Prev goes back: %r" % caption(s))

room = app._room
app._room = lambda: 1000
tap_next(s)
tap_next(s)
check(caption(s) == "IMG_0001.jpg, 4 of 4", "the oldest: %r" % caption(s))
check(near(colour(MID_X, MID_Y), GREY), "too big for memory: its thumbnail stays: %r" % (colour(MID_X, MID_Y),))
del phone.thumbs[10]
tap_next(s)
tap_next(s)
tap_next(s)
tap_next(s)
check("too big for this board's memory" in note(s), "with no thumbnail, it says it's too big: %r" % note(s))
app._room = room

phone.pulled = True
tap_next(s)
check(note(s).startswith("Lost Galaxy S21"), "a phone pulled out is said: %r" % note(s))
phone.pulled = False

s.choose([])
check(s.status.get_text() == app.OWN, "letting the phone go shows the device's own: %r" % s.status.get_text())
check(phone.closed, "and closes the phone")
check(note(s).startswith("No photos yet"), "none here says how to see a phone's: %r" % note(s))
s.close()

# -- a phone that hasn't been allowed yet

phone = Phone(FILES)
phone.locked = True
s, ep = opened(phone)
_headless.refresh()
check(note(s).startswith("Unlock Galaxy S21 and tap Allow"), "a locked phone: %r" % note(s))
phone.locked = False
s.fire_later()
check(caption(s) == "IMG_0003.jpg, 1 of 4", "once allowed, its photos show: %r" % caption(s))
s.close()

# -- tapping Allow restarts the phone's USB: the phone opened before is gone,
# and the same phone comes back a moment later under the same endpoint

phone = Phone(FILES)
phone.locked = True
s, ep = opened(phone)
_headless.refresh()
phone.pulled = True
del plugged[ep.id]
s.fire_later()
check(note(s) == "Opening Galaxy S21", "the phone going away as it's allowed: %r" % note(s))
s.fire_later()
check(note(s) == "Opening Galaxy S21", "it's looked for again while it's away: %r" % note(s))
check(phone.closed, "and the phone that went away is closed")
again = Phone(FILES)
plugged[ep.id] = Dev(again)
s.fire_later()
check(caption(s) == "IMG_0003.jpg, 1 of 4", "once it's back, its photos show: %r" % caption(s))
s.close()

phone = Phone(FILES)
phone.locked = True
s, ep = opened(phone)
phone.pulled = True
del plugged[ep.id]
s.fire_later()
for _ in range(app.REOPEN_TRIES + 1):
    s.fire_later()
check(note(s) == "Galaxy S21 was unplugged", "one that doesn't come back is said: %r" % note(s))
check(not s.later, "and isn't looked for any more")
s.close()

# -- the board's own photos

path = "_photos_own.jpg"
with open(path, "wb") as fh:
    fh.write(solid(BLUE))
own_photos[:] = [("flash/IMG_0001.jpg", path)]
s = Scope([])
app.main(s)
s.run()
check(s.status.get_text() == app.OWN and caption(s) == "_photos_own.jpg, 1 of 1", "nothing chosen: the device's own photos")
check(near(colour(MID_X, MID_Y), BLUE), "shown: %r" % (colour(MID_X, MID_Y),))
s.close()
os.remove(path)

# -- opened at a picture, as Files opens one

folder = "_photos_at"
os.mkdir(folder)
for name, c in (("a.jpg", RED), ("b.JPEG", GREEN), ("c.jpg", BLUE)):
    with open(folder + "/" + name, "wb") as fh:
        fh.write(solid(c))
with open(folder + "/notes.txt", "w") as fh:
    fh.write("not a picture")
own_photos[:] = []
s = Scope([])
s.at = folder + "/b.JPEG"
app.main(s)
s.run()
check(caption(s) == "b.JPEG, 2 of 3", "opened at a picture: it, among its folder's: %r" % caption(s))
check(s.status.get_text() == folder, "the status line names the folder: %r" % s.status.get_text())
check(near(colour(MID_X, MID_Y), GREEN), "the picture opened is shown: %r" % (colour(MID_X, MID_Y),))
tap_next(s)
check(caption(s) == "c.jpg, 3 of 3", "Next goes on through the folder: %r" % caption(s))
s.close()
s = Scope([])
s.at = folder + "/gone.jpg"
app.main(s)
s.run()
check(caption(s) == "a.jpg, 1 of 3", "a picture that isn't there starts at the first: %r" % caption(s))
s.close()
for name in os.listdir(folder):
    os.remove(folder + "/" + name)
os.rmdir(folder)

# -- the picker opens Photos for a phone, not for a drive

connections.shares_photos = lambda ep: ep.id.startswith("usb-storage:") and ep.label == "Galaxy S21"
check(connections.opens(Endpoint("usb-storage:04e8-6860-i0", "Galaxy S21")) == "photos", "choosing a phone opens Photos")
check(connections.opens(Endpoint("usb-storage:0781-5581-i0", "Cruzer")) is None, "choosing a flash drive opens nothing")
check(connections.opens(Endpoint("place:card", "SD card")) is None, "choosing the SD card opens nothing")

if failures:
    print("%d FAILED" % len(failures))
    sys.exit(1)
print("ALL PASSED on %s" % sys.implementation.name)
