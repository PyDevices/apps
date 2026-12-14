# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Watch the camera over HTTP or RTSP, with sound on supported devices."""

import json

import lvgl as lv
from multimer import ticks_diff, ticks_ms

from applibs.app import data, settings, wifi as net
from applibs.app.scope import AppScope
from applibs.ui import look as ui

from . import _panel, rtsp

RTSP_DEFAULTS = {"rtsp": False}
REPORT_MS = 10000
BOUNDARY = b"touchkitframe"


class _AudioScope(AppScope):
    # The microphone's Connections subscription ends with the encoder.
    def _snapshot_lvgl(self):
        pass


class Security:
    def __init__(self, app):
        self.app = app
        self.route = self.stream = self.audio_scope = self.detail = None
        self.note = ""
        self.pending = False
        self.clients = []
        self.quality = 50
        self.sent = self.jpeg_bytes = self.fed = self.frames = self.viewers = 0
        self.last_tick = self.last_report = ticks_ms()

    def open(self):
        app = self.app
        compact = app.round or (not app.side and app.bottom - app.top < 165)
        root, w, _ = app.layout(details=36 if compact else 110)
        if compact:
            button, self.details_label = ui.button(root, "Stream details", self.details, w=126, h=34, font=ui.small)
            button.align(lv.ALIGN.TOP_MID, 0, 0)
            self.detail = _panel(app.body, app.left, 0, w, app.bottom - app.top - 38)
            self.detail.set_style_bg_color(ui.PANEL, 0)
            self.detail.set_style_bg_opa(lv.OPA.COVER, 0)
            self.detail.add_flag(lv.obj.FLAG.HIDDEN)
            root = self.detail
        root.add_flag(lv.obj.FLAG.SCROLLABLE)
        root.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        root.set_style_pad_row(4, 0)
        self.ip, self.host = net.ip(), net.hostname()
        if self.ip:
            try:
                from omnipython import webserver

                self.route = webserver.route("/security", self.reply, title="Security camera")
                url = self.route.url
            except Exception as e:
                url = "No stream: %s" % e
            else:
                if self.host:
                    url = "http://%s.local/security/\n%s" % (self.host, url)
        else:
            url = "Connect to Wi-Fi to stream."
        ui.label(root, url, ui.tiny if w < 180 else ui.small, ui.WHITE).set_width(w)
        if rtsp.available() and self.ip:
            # Keep the existing switch in the Security app's data directory.
            self.data_dir = app.scope.data_dir_of("security")
            conf = settings.config(self, RTSP_DEFAULTS)
            b, self.switch_label = ui.button(root, "RTSP: Off", self.request_toggle, w=w - 4, h=34, font=ui.small)
            self.switch = b
            self.rtsp_address = ui.label(root, "", ui.small, ui.WHITE)
            self.rtsp_address.set_width(w)
            if conf["rtsp"]:
                self.start()
        self.live = ui.label(root, "", ui.small, ui.MUTED)
        self.live.set_width(w)
        self.report()

    def details(self):
        hidden = self.detail.has_flag(lv.obj.FLAG.HIDDEN)
        self.detail.set_flag(lv.obj.FLAG.HIDDEN, not hidden)
        self.details_label.set_text("Preview" if hidden else "Stream details")

    def request_toggle(self):
        self.pending = not self.pending

    def start(self):
        self.note = ""
        self.audio_scope = _AudioScope(self.app.scope.app)
        try:
            self.stream = rtsp.Stream(self.audio_scope, self.app.camera.size()[:2], on_error=self.error)
        except Exception as e:
            self.stop()
            self.error("RTSP can't start: %s" % e)
            return
        s = self.stream
        self.fed = 0
        self.switch.add_state(lv.STATE.CHECKED)
        self.switch_label.set_text("RTSP: On")
        self.rtsp_address.set_text(
            "%srtsp://%s:%d/\n%dx%d at %d fps%s"
            % ("rtsp://%s.local:%d/\n" % (self.host, rtsp.PORT) if self.host else "", self.ip, rtsp.PORT,
               s.width, s.height, rtsp.FPS, ", with sound" if s.mic is not None else "")
        )

    def stop(self):
        s, self.stream = self.stream, None
        try:
            if s is not None:
                s.close()
        finally:
            if self.audio_scope is not None:
                self.audio_scope.close()
                self.audio_scope = None
        self.viewers = 0
        self.note = ""
        if hasattr(self, "switch"):
            self.switch.remove_state(lv.STATE.CHECKED)
            self.switch_label.set_text("RTSP: Off")
            self.rtsp_address.set_text("")

    def error(self, text):
        self.note = text
        print("security camera:", text)

    def report(self):
        now = ticks_ms()
        elapsed = max(1, ticks_diff(now, self.last_tick))
        stream = self.stream
        n = len(self.clients)
        text = "MJPEG: %d watching" % n
        if n:
            text += ", %.1f fps, %d KB a frame, quality %d" % (self.sent * 1000 / elapsed, self.jpeg_bytes // 1024, self.quality)
        self.sent = 0
        if stream is not None:
            stats = stream.stats()
            self.viewers = stats.get("viewers", 0)
            text += "\nRTSP: %d watching" % self.viewers
            if self.viewers:
                text += ", %.1f fps, %d frames lost to slow viewers, %d sound packets lost" % (
                    (stream.fed - self.fed) * 1000 / elapsed, stats.get("drops", 0), stats.get("audio_lost", 0))
                if ticks_diff(now, self.last_report) >= REPORT_MS:
                    self.last_report = now
                    print("security camera: rtsp", stats)
            self.fed = stream.fed
        if self.note:
            text += "\n" + self.note
        self.live.set_text(text)
        self.last_tick = now

    def step(self, visible):
        if self.pending:
            self.pending = False
            if self.stream is None:
                self.start()
            else:
                self.stop()
            try:
                with open(data.join(self.data_dir, "config.json"), "w") as f:
                    json.dump({"rtsp": self.stream is not None}, f)
            except OSError as e:
                print("camera: couldn't keep RTSP:", e)
            self.report()
        self.frames += 1
        if self.stream is not None:
            self.stream.step(self.app.camera)
        watched = self.viewers or self.clients
        if self.detail is not None and not self.detail.has_flag(lv.obj.FLAG.HIDDEN):
            visible = False
        if visible and (not watched or self.frames % 4 == 0):
            self.app.show()
        if self.clients:
            self.send_frames()
        if ticks_diff(ticks_ms(), self.last_tick) >= 2000:
            self.report()

    def reply(self, req):
        path = req.subpath
        if path not in ("/", "/stream"):
            req.reply("Not found", 404, "text/plain")
            return
        try:
            quality = min(95, max(10, int(req.args().get("q", self.quality))))
        except (TypeError, ValueError):
            quality = self.quality
        if path == "/" and "text/html" in req.headers.get("accept", ""):
            req.reply(
                "<!doctype html><meta name=viewport content='width=device-width'>"
                "<title>Security camera</title><style>body{background:#0b0e14;color:#ccc;font:16px sans-serif}"
                "img{max-width:100%%;border-radius:8px}</style><h2>Security camera</h2>"
                '<img alt="Live camera" src="stream?q=%d">' % quality
            )
            return
        self.quality = quality
        conn = req.take()
        self.clients.append([conn, ticks_ms()])
        conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary="
                  + BOUNDARY + b"\r\nCache-Control: no-store\r\n\r\n")

    def send_frames(self):
        now = ticks_ms()
        img = None
        for client in self.clients[:]:
            conn, sent = client
            if conn.out:
                conn.flush()
            if conn.closed or (conn.out and ticks_diff(now, sent) > 4000):
                conn.close()
                self.clients.remove(client)
                continue
            if conn.out:
                continue
            if img is None:
                img = self.app.camera.capture_jpeg(self.quality)
                if not img:
                    return
                self.jpeg_bytes = len(img)
                header = b"--" + BOUNDARY + ("\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(img)).encode()
            conn.send(header)
            conn.send(img)
            conn.send(b"\r\n")
            conn.flush()
            client[1] = now
            self.sent += 1

    def close(self):
        try:
            self.stop()
        finally:
            if self.route is not None:
                self.route.remove()
            for conn, _ in self.clients:
                conn.close()
