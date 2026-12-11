# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What the TV shows while the board is Home, when the second screen is in Cast only or Split.

The second screen (`applibs.app.secondscreen`) keeps a clock on the TV while no
app is there. While Home is open, the TV shows the page chosen in Settings,
on the Second screen page, under "At Home, the TV shows":

- **Clock**: the board's name, the time and the date.
- **Photos**: the photos the Camera app took, a new one every few seconds.
- **Camera**: the board's camera, live (only on a board with one).
- **About**: what the board is, where it is on the network, and the stream.

Home calls `follow` with its scope. Each second it looks at the second
screen, and builds, changes or drops these pages to match: a cast that
starts or stops, a mode that changes, or a new choice in Settings.
"""

import sys

import lvgl as lv
from multimer import ticks_add, ticks_diff, ticks_ms

from applibs.app import clock as appclock
from applibs.app import places, services
from applibs.media import cam
from applibs.app import wifi as net
from applibs.ui import look as ui
from applibs.ui.theme import DARK
from applibs.app.clock import sleep_ms

#: How long each photo stays, in milliseconds.
PHOTO_MS = 8000
#: How often the pages look at the second screen, in milliseconds.
LOOK_MS = 1000
BACKGROUND = DARK["BG"]


def _service():
    """The second screen, while it has a TV display of its own (Cast only or Split)."""
    tv = services.get("secondscreen")
    if tv is None or tv.display is None:
        return None
    return tv


class Pages:
    """The TV's pages on the second screen *tv*'s display, for Home's *scope*.

    The clock is the second screen's own home screen; the photos, the camera
    and About are each a screen made here, on the TV's display, when it's
    shown, and deleted when another page takes its place or `close` runs.
    Only one is ever made at a time, so the second screen sees it as an
    app's screen and keeps its display until it's gone.
    """

    def __init__(self, scope, tv):
        self.scope = scope
        self.tv = tv
        self.disp = tv.display
        self.page = None
        self.scr = None  # this page's own screen, or None on the clock
        self.keep = {}
        self.photos = []
        self.photo_i = 0
        self.flip = 0
        self.cam = None
        self.held = False

    def _screen(self, page):
        board = lv.display_get_default()
        self.disp.set_default()
        try:
            scr = lv.obj(None)
        finally:
            board.set_default()
        scr.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
        scr.set_style_bg_opa(lv.OPA.COVER, 0)
        scr.set_style_text_color(lv.color_hex(0xFFFFFF), 0)
        scr.set_style_text_font(ui.big, 0)
        scr.remove_flag(lv.obj.FLAG.SCROLLABLE)
        getattr(self, "_build_" + page)(scr)
        return scr

    @staticmethod
    def _label(parent, text, font, color):
        lbl = lv.label(parent)
        lbl.set_text(text)
        lbl.set_style_text_font(font, 0)
        lbl.set_style_text_color(lv.color_hex(color), 0)
        return lbl

    # -- the pages --------------------------------------------------------------

    def show(self, page):
        """Show *page*: ``"clock"``, ``"photos"``, ``"camera"`` or ``"about"``."""
        if page == self.page:
            return
        if self.page == "camera":
            self._camera_off()
        self.page = page
        old = self.scr
        if page == "clock":
            self.scr = None
            lv.screen_load(self.tv.home)
        else:
            self.scr = self._screen(page)
            lv.screen_load(self.scr)
        self._drop(old)
        if page == "photos":
            self._load_photos()
        elif page == "camera":
            self._camera_on()
        elif page == "about":
            self._about()

    def tick(self):
        if self.page == "photos" and ticks_diff(ticks_ms(), self.flip) >= 0:
            self.next_photo(1)
        elif self.page == "about":
            self._about()
        elif self.page == "camera" and self.cam is not None:
            dt = ticks_diff(ticks_ms(), self.cam_t0) or 1
            self.cam_note.set_text("%.0f frames a second" % (self.cam_frames * 1000 / dt))
            self.cam_frames = 0
            self.cam_t0 = ticks_ms()

    # Photos: one at a time, the newest first, a new one every PHOTO_MS.

    def _build_photos(self, scr):
        self.photo_img = lv.image(scr)
        self.photo_img.align(lv.ALIGN.CENTER, 0, -20)
        self.photo_cap = self._label(scr, "", ui.font, 0xB0B8C8)
        self.photo_cap.align(lv.ALIGN.BOTTOM_MID, 0, -24)

    def _load_photos(self):
        if not self.held:
            places.hold(self.scope)  # the card's photos, read-only, while Home is open
            self.held = True
        self.photos = [p for _, p in cam.photos(self.scope)]
        self.photo_i = -1
        self.next_photo(1)

    def next_photo(self, step):
        self.flip = ticks_add(ticks_ms(), PHOTO_MS)
        if not self.photos:
            self.photo_cap.set_text("No photos yet: take some with the Camera app.")
            self.photo_cap.align(lv.ALIGN.CENTER, 0, 0)
            return
        self.photo_i = (self.photo_i + step) % len(self.photos)
        path = self.photos[self.photo_i]
        w, h = self.tv_size()
        try:
            with open(path, "rb") as f:
                data = f.read()
            px, pw, ph = ui.decode_jpeg(data, w - 80, h - 100)
        except Exception as e:  # noqa: BLE001 - say so on the TV, and go on to the next
            self.photo_cap.set_text("%s: %s" % (places.shown(path), e))
            self.photo_cap.align(lv.ALIGN.BOTTOM_MID, 0, -24)
            return
        ui.rgb565_image(self.photo_img, px, pw, ph, self.keep)
        self.photo_img.align(lv.ALIGN.CENTER, 0, -20)
        self.photo_cap.set_text("%s    %d of %d" % (path.rsplit("/", 1)[-1], self.photo_i + 1, len(self.photos)))
        self.photo_cap.align(lv.ALIGN.BOTTOM_MID, 0, -24)

    def tv_size(self):
        return self.disp.get_horizontal_resolution(), self.disp.get_vertical_resolution()

    # About: what the board is, and where.

    def _build_about(self, scr):
        title = self._label(scr, "About", ui.huge, 0x26A69A)
        title.set_pos(120, 60)
        self.about_text = self._label(scr, "", ui.big, 0xFFFFFF)
        self.about_text.set_pos(120, 180)
        # The machine's name can be longer than the TV is wide: wrap it.
        self.about_text.set_width(self.tv_size()[0] - 240)
        self.about_text.set_long_mode(lv.label.LONG_MODE.WRAP)

    def _about(self):
        name = net.hostname()
        w, h = self.tv_size()
        stats = self.tv.stats()
        target = self.tv.target
        lines = [
            "%s %s on %s" % (
                sys.implementation.name,
                ".".join(str(v) for v in sys.implementation.version[:3]),
                getattr(sys.implementation, "_machine", sys.platform),
            ),
            "On the network as %s (%s)" % ((name + ".local") if name else "?", net.ip() or "no network"),
        ]
        if target is not None:
            lines.append("Showing on %s, %d x %d" % (target.label, w, h))
        if "fps" in stats:
            lines.append("About %d frames a second" % stats["fps"])
        t = appclock.local_time()  # the zone the clock on the TV's home uses
        lines.append("")
        lines.append(appclock.clock_text(t[3], t[4]))
        self.about_text.set_text("\n".join(lines))

    # Camera: the picture goes straight into the frame the stream sends.

    def _build_camera(self, scr):
        cap = self._label(scr, lv.SYMBOL.VIDEO + "\nLive", ui.big, 0x7A8494)
        cap.set_pos(24, 40)
        self.cam_note = self._label(scr, "", ui.font, 0x7A8494)
        self.cam_note.set_pos(24, self.tv_size()[1] - 60)

    def _camera_on(self):
        sink = self.tv.sink
        buf = getattr(sink, "_buf", None)
        if buf is None:
            self.cam_note.set_text("The camera shows only on a TV this board streams to.")
            return
        opts = cam.options(self.scope)
        try:
            self.cam = cam.open_camera(opts)
            cam.apply_controls(self.cam, opts)
        except Exception as e:  # noqa: BLE001 - say so on the TV
            self.cam = None
            self.cam_note.set_text(cam.no_camera_text(e, "Home"))
            return
        # The camera's scaler writes by DMA, which wants its buffer on a
        # 64-byte boundary: a view that starts on one, a picture one row
        # shorter, and x moved left by the pixels skipped.
        import uctypes

        w, h = self.tv_size()
        off = (-uctypes.addressof(buf)) % 64
        self.cam_fb = memoryview(buf)[off:]
        self.cam_h = h - 1 if off else h
        cw, ch = self.cam.size()[:2]
        pw = self.cam_h * cw // ch
        self.cam_box = (w - pw - off // 2, 0, pw, self.cam_h)
        self.cam_frames = 0
        self.cam_t0 = ticks_ms()
        self.scope.foreground(self._camera_loop)

    def _camera_loop(self):
        c = self.cam
        if c is None:
            return
        x, y, w, h = self.cam_box
        try:
            if c.capture_scaled(self.cam_fb, self.tv_size()[0], self.cam_h, x=x, y=y, w=w, h=h, timeout=200) is not None:
                self.tv.sink.show()
                self.cam_frames += 1
        except Exception as e:  # noqa: BLE001 - say so on the TV
            self._camera_off()
            self.cam_note.set_text("camera: %s" % (e,))
            return
        sleep_ms(5)

    def _camera_off(self):
        self.scope.foreground(None)
        c, self.cam = self.cam, None
        if c is not None:
            c.deinit()

    def _drop(self, scr):
        if scr is None:
            return
        try:
            scr.delete()
        except Exception as e:  # noqa: BLE001
            print("home: TV page delete:", e)
        self.keep = {}

    def close(self):
        """Give the TV back to the second screen and delete this page's
        screen. After the cast stopped or moved, the second screen kept
        the old display for it, and lets it go now."""
        self._camera_off()
        if self.held:
            places.release(self.scope)
            self.held = False
        scr, self.scr = self.scr, None
        self.page = None
        if scr is None:
            return
        if self.tv.display is self.disp:
            lv.screen_load(self.tv.home)
        self._drop(scr)
        self.tv.show_home()


def follow(scope):
    """Show the TV's page while Home's *scope* is open, and follow the second
    screen as it starts, stops or changes. Returns a function that gives the
    current `Pages`, or None, for a test or the console."""
    st = {"pages": None}

    def look(t=None):
        tv = _service()
        pages = st["pages"]
        if pages is not None and (tv is not pages.tv or tv.display is not pages.disp):
            # The cast stopped or moved: these pages were on its display.
            pages.close()
            pages = st["pages"] = None
        if tv is None:
            return
        if pages is None:
            pages = st["pages"] = Pages(scope, tv)
        pages.show(tv.home_page)
        pages.tick()

    def close():
        pages, st["pages"] = st["pages"], None
        if pages is not None:
            pages.close()

    scope.on_close(close)
    scope.every(LOOK_MS, look)
    look()
    return lambda: st["pages"]
