# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send and show pictures in the three video modes."""

import lvgl as lv
import medialink
from multimer import ticks_diff, ticks_ms

from applibs.app import connections
from applibs.ui import look as ui

from .session import close_device

REPORT_MS = 5000


class Image:
    """Show received JPEGs in the LVGL app surface."""

    def __init__(self, parent, rect):
        self.box = ui.plain(lv.obj(parent))
        self.place(rect)
        self.image = lv.image(self.box)
        self.image.center()
        self.keep = {}

    def place(self, rect):
        x, y, self.w, self.h = rect
        self.box.set_pos(x, y)
        self.box.set_size(self.w, self.h)

    def show(self, jpeg):
        pixels, w, h = ui.decode_jpeg(jpeg, self.w, self.h)
        if w > self.w or h > self.h:
            raise ValueError("picture is too big for this view")
        ui.rgb565_image(self.image, pixels, w, h, self.keep)


class Pictures:
    """The camera and picture sink for one side of a video call."""

    def __init__(self, session, receives):
        self.session = session
        self.link = session.link
        self.video = medialink.Video(self.link)
        self.camera = self.screen = None
        self.owns_camera = False
        self.taken = self.reported = ticks_ms()
        self.counted = self.shown = 0
        self.failed = False
        self.receives = receives
        self.interval = 1000 // session.setup["fps"]
        self.sends = session.control in ("door_video", "stream") or session.mode == "videophone"
        if self.sends:
            self.open_camera()
        self.rect = None
        if receives:
            self.place_screen()

    def open_camera(self):
        session = self.session
        setup = session.setup
        try:
            if setup["pictures"]:
                self.camera = medialink.FileCamera(setup["pictures"])
                self.owns_camera = True
                return
            try:
                import board_peripherals
                import cameraio
            except ImportError:
                # HostCamera follows the Connections picker and owns its close hook.
                self.camera = connections.HostCamera(session.scope, size=setup["size"],
                                                     quality=setup["quality"], on_error=session.note)
                return
            self.camera = board_peripherals.camera()
            self.owns_camera = True
            self.camera.reconfigure(pixel_format=cameraio.PixelFormat.JPEG,
                                    frame_size=getattr(cameraio.FrameSize, setup["size"]))
            self.camera.quality = setup["quality"]
        except Exception as exc:
            self.close()
            session.note("No camera. %s" % exc)

    def place_screen(self):
        scope = self.session.scope
        rect = self.session.picture_area()
        if rect == self.rect:
            return
        self.rect = rect
        x, y, w, h = rect
        if isinstance(self.screen, Image):
            self.screen.place((x, y, w, max(0, h)))
        elif h <= 0:
            self.screen = None
        elif self.session.mode == "video_doorbell" or getattr(scope, "control", None) is not None:
            self.screen = Image(scope.root, rect)
            self.session.notice.move_foreground()
        else:
            # The driver draws over LVGL, so give it only the space above the notice.
            try:
                from board_config import display_drv

                left, top = (scope.rect or (0, 0))[:2]
                self.screen = medialink.Screen(display_drv, rect=(left + x, top + y, w, h))
            except Exception as exc:
                self.screen = None
                self.session.note("No picture display. %s" % exc)

    def step(self, now):
        video, session = self.video, self.session
        if self.camera is not None and self.link.alive and video.ready and ticks_diff(now, self.taken) >= self.interval:
            self.taken = now
            try:
                jpeg = self.camera.take()
                if jpeg is not None:
                    video.send(bytes(jpeg), now)
            except Exception as exc:
                if not self.failed:
                    session.note("Can't send pictures. %s" % exc)
                    self.failed = True
        if session.closed:
            return
        video.service()
        if self.receives:
            self.place_screen()
            frame = video.receive()
            if frame is not None and self.screen is not None and self.rect[3] > 0:
                try:
                    result = self.screen.show(frame.payload)
                    if isinstance(self.screen, Image) or result is not None:
                        self.shown += 1
                    elif not self.failed:
                        session.note("Can't show pictures. %s" % self.screen.last_error)
                        self.failed = True
                except Exception as exc:
                    if not self.failed:
                        session.note("Can't show pictures. %s" % exc)
                        self.failed = True
                # Decoding a VGA picture and redrawing it together can take
                # longer than the mic can catch up in one pass. Send the
                # audio collected during decode before LVGL redraws the image.
                if session.control == "inside" and session.intercom is not None and session.intercom.talking:
                    session.intercom.service()
        elapsed = ticks_diff(now, self.reported)
        if elapsed >= REPORT_MS:
            self.report(elapsed)
            self.reported = now

    def report(self, elapsed):
        session = self.session
        video = self.video.stats
        sound = session.intercom.stats if session.intercom is not None else {}
        lines = []
        if self.sends:
            lines.append("%d pictures sent" % video["sent"])
        if self.receives:
            lines.append("%d shown, %s ms late" % (self.shown, video["max_latency_ms"] or 0))
            lines.append("Sound %s ms, %d underruns" % (sound.get("latency_ms") or 0, sound.get("underruns", 0)))
        if session.mode == "surveillance_camera":
            total = video["sent"] if self.sends else self.shown
            lines.append("%.1f pictures/s" % ((total - self.counted) * 1000 / elapsed))
            self.counted = total
        session.stats.set_text("\n".join(lines))
        print("%s: %s" % (session.title, ", ".join(lines)))
        video["max_latency_ms"] = None

    def close(self):
        if self.owns_camera:
            close_device(self.camera)
        self.camera = self.screen = None
