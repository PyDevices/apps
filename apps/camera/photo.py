# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Take and share JPEG photos from the camera."""

import errno
import os

import lvgl as lv

from applibs.app import fileactions, places, wifi as net
from applibs.app.clock import sleep_ms
from applibs.media import cam
from applibs.ui import look as ui, symbols

QUALITY = 85
THUMB = 160


def _save(path, data):
    """Write *data* to *path*: None when it's all there, else why it isn't."""
    why = "the file came out short"
    for attempt in range(3):
        try:
            with open(path, "wb") as f:
                f.write(data)
            if os.stat(path)[6] == len(data):
                return None
        except OSError as e:
            print("camera: write", path, e)
            why = _why(e, path)
        sleep_ms(100)
    try:
        os.remove(path)  # don't leave an empty or short file behind
    except OSError:
        pass
    return why


def _why(err, path):
    """A failed write, as a person reads it."""
    if err.args and err.args[0] == errno.ENOSPC:
        return "%s is full" % cam.places.shown(path.rsplit("/", 1)[0])
    return str(err)


def _escape(text):
    return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


class Photo:
    def __init__(self, app):
        self.app = app
        self.route = None
        self.sends = []
        self.thumb = None
        self.keep = {}
        self.pending = False

    def open(self):
        app = self.app
        places.hold(self, write=True)
        root, w, h = app.layout(details=38 if app.round else 74)
        b, text = ui.button(root, "Shoot", lambda: setattr(self, "pending", True), w=min(112, w - 66), h=36, font=ui.small, color=ui.ACCENT)
        if w >= 178:
            symbols.image(b, "photo_camera", 17, ui.WHITE).align(lv.ALIGN.LEFT_MID, 1, 0)
            text.align(lv.ALIGN.RIGHT_MID, -1, 0)
        b.set_pos(0, 0)
        self.share = fileactions.button(root, app.scope, lambda: app.last, font=ui.small)
        self.share.set_size(64, 36)
        self.share.set_pos(min(112, w - 66) + 2, 0)
        if app.round:
            root.set_flex_flow(lv.FLEX_FLOW.ROW)
            root.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER)
            root.set_style_pad_column(2, 0)
        url = ""
        if net.ip():
            try:
                from omnipython import webserver

                self.route = webserver.route("/camera", self.reply, title="Camera")
                url = self.route.url
            except Exception as e:
                url = "No web page: %s" % e
        try:
            where = "Photos go to %s" % cam.save_folder()
        except OSError as e:
            where = "Photos can't be saved: %s" % e
        if h >= 60:
            info = ui.label(root, "", ui.tiny if w < 180 else ui.small, ui.MUTED)
            info.set_width(w)
            info.set_pos(0, 41)
            name = net.hostname() if url.startswith("http") else None
            info.set_text(where + ("\nhttp://%s.local/camera/" % name if name else "") + ("\n" + url if url else ""))
        elif not app.last:
            app.note.set_text(where.replace("Photos go to ", "Photos: "))
        if app.side and h >= 290:
            self.thumb = lv.image(root)
            self.thumb.set_pos(0, 110)
            if app.last:
                try:
                    with open(app.last, "rb") as f:
                        self.thumbnail(f.read())
                except OSError:
                    pass

    def thumbnail(self, img):
        try:
            px, w, h = ui.decode_jpeg(img, THUMB)
            ui.rgb565_image(self.thumb, px, w, h, self.keep)
        except (ImportError, OSError, ValueError):
            pass  # The JPEG is saved even where there's no thumbnail decoder.

    def shoot(self):
        app = self.app
        img = app.camera.capture_jpeg(QUALITY)
        if not img:
            app.note.set_text("No frame")
            return
        try:
            path = cam.next_name(app.scope)
        except OSError as e:
            app.note.set_text("Nowhere to save: %s" % e)
            return
        why = _save(path, img)
        if why is not None:
            app.note.set_text("Couldn't save: %s" % why)
            return
        app.last = path
        if self.thumb is not None:
            self.thumbnail(img)
        fileactions.refresh(self.share)
        app.note.set_text("Saved %s" % path.rsplit("/", 1)[1])

    def reply(self, req):
        path = req.subpath
        photos = cam.photos(self.app.scope)
        if req.method == "POST" and path.startswith("/delete/"):
            key = path[8:]
            for k, p in photos:
                if key == "all" or k == key:
                    try:
                        os.remove(p)
                    except OSError as e:
                        print("camera web: delete %s: %s" % (p, e))
            req.redirect("/camera/")
            return
        if path.startswith("/photo/"):
            for k, p in photos:
                if k == path[7:]:
                    file = open(p, "rb")
                    conn = req.take()
                    self.sends.append((conn, file))
                    conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: image/jpeg\r\nConnection: close\r\n\r\n")
                    return
            req.reply("No such photo", 404, "text/plain")
            return
        if path != "/":
            req.reply("Not found", 404, "text/plain")
            return
        rows = "".join(
            '<div class=photo><a href="photo/{0}"><img src="photo/{0}" loading="lazy"></a><br>{1}'
            ' <form method=post action="delete/{0}" onsubmit="return confirm(\'Delete this photo?\')">'
            "<button>Delete</button></form></div>".format(_escape(k), _escape(k.replace("/", ": ")))
            for k, p in photos
        )
        if photos:
            rows = ('<form method=post action="delete/all" onsubmit="return confirm(\'Delete every photo?\')">'
                    "<button>Delete all</button></form><br>") + rows
        req.reply(
            "<!doctype html><meta name=viewport content='width=device-width'>"
            "<title>Camera</title><style>body{font:16px sans-serif;background:#0b0e14;color:#ccc}"
            ".photo{display:inline-block;margin:6px;vertical-align:top}"
            "img{width:220px;max-width:100%;border-radius:8px}form{display:inline}"
            "button{background:#3a2028;color:#f9b;border:1px solid #634;border-radius:6px;padding:4px 8px}"
            "</style><h2>Camera</h2>" + (rows or "<p>No photos yet. Press Shoot in Camera.</p>")
        )

    def step(self, visible):
        if self.pending:
            self.pending = False
            self.shoot()
        if visible:
            self.app.show()
        for conn, f in self.sends[:]:
            if conn.out and conn.flush():
                continue
            chunk = None if conn.closed else f.read(16384)
            if chunk:
                conn.send(chunk)
            else:
                f.close()
                conn.close()
                self.sends.remove((conn, f))

    def close(self):
        try:
            if self.route is not None:
                self.route.remove()
            for conn, f in self.sends:
                f.close()
                conn.close()
        finally:
            places.release(self)
