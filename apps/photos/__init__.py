# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Photos: the pictures on a phone or a camera plugged into the board, one
at a time.

Plug a phone into the board's USB host port, set it to File transfer or
Photo transfer, and choose it under Storage in Connections: Photos opens on
the newest picture in its DCIM folder. A camera works the same way. Prev
and Next step through them, and the line under the picture says which one
it is.

A phone shares nothing until it's unlocked and someone taps Allow on its
"Allow access to phone data?" prompt; until then Photos says so, and goes on
as soon as it's allowed. A HEIF photo, which newer phones take by default,
shows the phone's small JPEG of it, as does a picture too big for the
board's memory.

With nothing chosen it shows the photos the camera apps saved on the board
(`applibs.media.cam.photos`). Opened at a picture (Open in Files, which sets
``scope.at``), it shows the pictures in that picture's folder, starting with
that one, until a phone or a camera is chosen.
"""

import errno
import gc

import lvgl as lv
from applibs.app import connections, places
from applibs.media import cam
from applibs.ui import look as ui

from .album import CHUNK, Fetch, FolderAlbum, PhoneAlbum, opens, orientation, pictures_at

try:
    from usbdev.host import endpoints, mtp
except ImportError:  # no USB host: only the board's own photos
    endpoints = mtp = None

#: How often a picture's next piece is read, in ms.
TICK_MS = 10
#: How often a phone that isn't sharing its files yet is asked again, in ms.
RETRY_MS = 2000
#: How many times a phone that went away while being opened is looked for
#: again, `RETRY_MS` apart, before Photos says it's gone.
REOPEN_TRIES = 5
#: Memory kept free beside a picture being read, in bytes.
MARGIN = 256 * 1024
#: How LVGL turns a picture, by its EXIF orientation, in tenths of a degree clockwise.
TURNS = {3: 1800, 6: 900, 8: 2700}
#: The status line with no phone or camera chosen.
OWN = "Photos on this device"


def _room():
    """Bytes free for a picture, or None where memory isn't counted (CPython)."""
    gc.collect()
    free = getattr(gc, "mem_free", None)
    return free() if free is not None else None


def main(scope):
    root = scope.root
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    status = ui.status(scope)
    w, h = scope.size
    small_area = ui.compact(scope)
    row = 44 if small_area else 64
    box_w, box_h = w - 16, h - row - 16

    picture = lv.image(root)
    note = ui.label(root, "", ui.font, ui.WHITE)
    note.set_width(w - 48)
    note.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    note.align(lv.ALIGN.CENTER, 0, -row // 2)
    keep = {}

    prev, _ = ui.button(root, lv.SYMBOL.LEFT, lambda: step(-1), w=row * 2, h=row - 8)
    prev.align(lv.ALIGN.BOTTOM_LEFT, 8, -4)
    nxt, _ = ui.button(root, lv.SYMBOL.RIGHT, lambda: step(1), w=row * 2, h=row - 8)
    nxt.align(lv.ALIGN.BOTTOM_RIGHT, -8, -4)
    caption = ui.label(root, "", ui.small, ui.MUTED)
    caption.set_width(max(40, w - row * 4 - 32))
    caption.set_long_mode(lv.label.LONG_MODE.DOTS)
    caption.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    caption.align(lv.ALIGN.BOTTOM_MID, 0, -(row - ui.small.line_height) // 2)

    st = {"album": None, "items": [], "at": 0, "fetch": None, "turn": 0, "endpoint": None}
    mounted = cam.mount_sd(readonly=True)
    scope.on_close(lambda: cam.unmount_sd(mounted))

    def say(text):
        note.set_text(text)
        if text:
            note.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            note.add_flag(lv.obj.FLAG.HIDDEN)

    def blank():
        picture.add_flag(lv.obj.FLAG.HIDDEN)

    def show(data, turn):
        """Decode JPEG *data* and fit it in the box, turned *turn*."""
        on_side = turn in (900, 2700)
        fit_w, fit_h = (box_h, box_w) if on_side else (box_w, box_h)
        px, pw, ph = ui.decode_jpeg(data, fit_w, fit_h)
        ui.rgb565_image(picture, px, pw, ph, keep)
        scale = min(fit_w * 256 // pw, fit_h * 256 // ph)
        picture.set_scale(scale)
        picture.set_rotation(turn)
        picture.align(lv.ALIGN.CENTER, 0, -row // 2)
        picture.remove_flag(lv.obj.FLAG.HIDDEN)

    def stop_fetch():
        st["fetch"] = None

    def lost(err):
        stop_fetch()
        blank()
        say("Lost %s: %s" % (st["album"].name if st["album"] else "the pictures", err))

    def open_item(i):
        stop_fetch()
        items = st["items"]
        if not items:
            return
        i %= len(items)
        st["at"] = i
        album = st["album"]
        item = items[i]
        try:
            caption.set_text("%s, %d of %d" % (album.title(item), i + 1, len(items)))
            size = album.size(item)
            room = _room()
            whole = album.jpeg(item) and size > 0 and (room is None or size + box_w * box_h * 8 + MARGIN < room)
            if whole:
                fetch = Fetch(album, item)
                fetch.step()
                head = fetch.data[: fetch.got]
            else:
                fetch = None
                head = album.read(item, 0, min(CHUNK, size)) if album.jpeg(item) else b""
            turn = TURNS.get(orientation(head), 0)
            st["turn"] = turn
            thumb = album.thumb(item)
        except OSError as e:
            lost(e)
            return
        shown = False
        if thumb:
            try:
                show(thumb, turn)
                shown = True
            except (OSError, ValueError) as e:
                print("photos: thumbnail of %s: %s" % (album.title(item), e))
        if not shown:
            blank()
        if whole:
            say("" if shown else "Loading")
            st["fetch"] = fetch
        elif not album.jpeg(item):
            say("" if shown else "%s is a HEIF photo, and the phone has no JPEG of it" % album.title(item))
        else:
            say("" if shown else "%s is too big for this board's memory" % album.title(item))

    def tick(_t=None):
        fetch = st["fetch"]
        if fetch is None:
            return
        try:
            done = fetch.step()
        except OSError as e:
            lost(e)
            return
        if not done:
            return
        st["fetch"] = None
        try:
            show(fetch.data, st["turn"])
            say("")
        except (OSError, ValueError, MemoryError) as e:
            say("Can't show %s: %s" % (fetch.album.title(fetch.item), e))

    def step(by):
        open_item(st["at"] + by)

    def use(album, first=0, ep=None):
        """Show *album*'s pictures from the *first* (the newest), or say why
        there are none. *ep* is the phone's endpoint, for a phone."""
        old = st["album"]
        if old is not None and old is not album:
            stop_fetch()
            try:
                old.close()
            except OSError:
                pass
        st["album"] = album
        status.set_text(album.name)
        try:
            st["items"] = album.list()
        except OSError as e:
            st["items"] = []
            blank()
            caption.set_text("")
            if mtp is not None and isinstance(e, mtp.NoStorageError):
                say("Unlock %s and tap Allow when it asks to allow access to its data." % album.name)
                scope.after(RETRY_MS, lambda _t=None: st["album"] is album and use(album, ep=ep))
            elif ep is not None and getattr(e, "errno", None) == errno.ENODEV:
                # Tapping Allow restarts the phone's USB, so the phone opened
                # before is gone; the same phone comes back a moment later.
                say("Opening %s" % album.name)
                scope.after(RETRY_MS, lambda _t=None: st["album"] is album and reopen(ep, REOPEN_TRIES))
            else:
                say("Can't list the pictures on %s: %s" % (album.name, e))
            return
        if not st["items"]:
            blank()
            caption.set_text("")
            if isinstance(album, PhoneAlbum):
                say("No photos in %s's DCIM folder." % album.name)
            else:
                say("No photos yet. Plug in a phone or a camera and choose it under Storage in Connections.")
            return
        open_item(first)

    def own():
        use(FolderAlbum(cam.photos(scope), OWN))

    def follow(chosen):
        ep = None
        for e in chosen:
            if connections.shares_photos(e):
                ep = e
                break
        if ep is not None and st["endpoint"] == ep.id and isinstance(st["album"], PhoneAlbum):
            return
        st["endpoint"] = ep.id if ep is not None else None
        if ep is None:
            own()
            return
        open_phone(ep)

    def open_phone(ep, tries=0):
        """Open the phone *ep* and show its pictures. While *tries* are
        left, a phone that isn't there is looked for again."""
        dev = endpoints.device(ep)
        if dev is None:
            if tries:
                scope.after(RETRY_MS, lambda _t=None: st["endpoint"] == ep.id and open_phone(ep, tries - 1))
            else:
                say("%s was unplugged" % ep.label)
            return
        try:
            phone = mtp.MTP(dev)
        except (OSError, ValueError) as e:
            blank()
            say("Can't open %s: %s" % (ep.label, e))
            return
        use(PhoneAlbum(phone, ep.label), ep=ep)

    def reopen(ep, tries):
        """Open the phone *ep* again, after the one opened went away."""
        if st["endpoint"] != ep.id:
            return
        close_album()
        open_phone(ep, tries)

    def close_album():
        album = st["album"]
        st["album"] = None
        if album is not None:
            try:
                album.close()
            except OSError:
                pass

    scope.on_close(close_album)
    scope.every(TICK_MS, tick)
    chosen = scope.follow("storage", follow)
    at = getattr(scope, "at", None)
    if isinstance(at, str) and opens(at):
        places.hold(scope)  # the picture may be on the card or a drive
        use(*pictures_at(at))
    else:
        follow(chosen)
