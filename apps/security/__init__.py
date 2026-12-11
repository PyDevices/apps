# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Security cam: the camera streamed as MJPEG and RTSP, with a preview on the panel.

Open the address on the screen in VLC (Media > Open Network Stream) or any
browser. The stream is ``/security/`` on the board's web server
(`omnipython.webserver`), listed on its front page with the other apps'. MJPEG is one HTTP response carrying JPEG after JPEG, which every
player and browser understands. The P4's encoder makes each JPEG; the
network is what limits the frame rate, so ``?q=`` on the address sets the
quality (default ``QUALITY``): lower is smaller and faster.

On an ESP32-P4, turn on RTSP for a network video recorder (Frigate, Home
Assistant) or VLC: ``rtsp://<board>:8554/`` is the camera as H.264 with the
microphone's sound, beside the MJPEG stream (`apps.security.rtsp`). The
switch is kept in ``config.json`` in the app's data folder as ``"rtsp"``.

The camera has one user. The foreground loop takes a preview frame for the
panel and, while anyone is watching, a JPEG for the stream; each viewer gets
the newest JPEG once it has taken the last one, so a slow viewer skips
frames rather than falling behind. Nothing here runs in a thread. Flip,
mirror, light and brightness are the Camera app's.

On a computer running CPython the camera is the computer's, chosen under
Camera in Connections (it needs ffmpeg and Pillow).

Without a camera the app says so, and Home goes back as usual.
"""

import json

import lvgl as lv
from multimer import ticks_diff, ticks_ms

from applibs.app import data
from applibs.media import cam
from applibs.app import wifi as net, settings
from applibs.ui import look as ui
from applibs.app.clock import sleep_ms
from omnipython import webserver

from . import rtsp

PATH = "/security"  # the stream's place on the board's web server
QUALITY = 50
PREVIEW = 400
BOUNDARY = "touchkitframe"
FRAME_SECONDS = 4  # a viewer that can't take a whole frame in this long is dropped
CONFIG = "config.json"
DEFAULTS = {"rtsp": False}
REPORT_MS = 10_000  # how often the RTSP stream's counters go to the console while anyone watches

state = None  # the open app's state, for the console


def main(scope):
    global state
    root = scope.root
    status = ui.status(scope)
    W, H = scope.size
    RX, RY = scope.rect[:2]

    opts = cam.options(scope)
    try:
        c0 = cam.open_camera(opts)
    except Exception as e:
        ui.missing(scope, "no camera", cam.no_camera_text(e, "Security cam"))
        return

    st = state = {
        "cam": None, "open": True, "jpeg": None, "seq": 0, "viewers": 0,
        "sent": 0, "dropped": 0, "t0": ticks_ms(), "q": QUALITY,
        "rtsp": None, "rtsp_note": "", "rtsp_fed": 0, "rtsp_viewers": 0, "rtsp_stats": None, "reported": ticks_ms(),
    }  # fmt: skip

    cam.apply_controls(c0, opts)
    st["cam"] = c0
    cw, chh = c0.size()[:2]
    pw, ph = cam.preview_size(c0, PREVIEW)
    x0, y0 = 24, 8 + (PREVIEW - ph) // 2
    pv = cam.Preview(root, x0, y0, pw, ph, (RX, RY))

    rx = 24 + PREVIEW + 24
    rw = W - rx - 24
    title = ui.label(root, lv.SYMBOL.EYE_OPEN + "  Watching", ui.big, ui.ACCENT)
    title.set_pos(rx, 12)
    col = lv.obj(root)
    ui.plain(col)
    col.set_pos(rx, 64)
    col.set_size(rw, H - 64)
    col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    col.set_style_pad_row(16, 0)
    where = ui.label(col, "", ui.font, ui.WHITE)
    where.set_width(rw)

    ip = net.ip()
    name = net.hostname()
    route = None
    if ip:
        try:
            route = webserver.route(PATH, lambda req: watch(req), title="Security cam")
        except Exception as e:
            where.set_text("No stream: %s" % (e,))
        else:
            where.set_text("In VLC or a browser:\n%s%s" % ("http://%s.local%s/\n" % (name, PATH) if name else "", route.url))
    else:
        where.set_text("No Wi-Fi: nothing to stream to.")

    # -- RTSP, where the board has the encoder -------------------------------------

    rtsp_where = None
    if rtsp.available() and ip:
        conf = settings.config(scope, DEFAULTS)
        row = lv.obj(col)
        ui.plain(row)
        row.set_size(rw, lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        ui.label(row, "RTSP with sound, for a recorder", ui.font, ui.WHITE)
        sw = lv.switch(row)
        rtsp_where = ui.label(col, "", ui.small, ui.WHITE)
        rtsp_where.set_width(rw)

        def keep():
            # Not while the stream runs: a flash write stalls it on a board.
            try:
                with open(data.join(scope.data_dir, CONFIG), "w") as f:
                    json.dump({k: conf[k] for k in DEFAULTS}, f)
            except OSError as e:
                print("security cam: couldn't keep the settings:", e)

        def note(text):
            st["rtsp_note"] = text
            print("security cam:", text)

        def rtsp_on():
            try:
                st["rtsp"] = rtsp.Stream(scope, (cw, chh), on_error=note)
            except Exception as e:
                st["rtsp"] = None
                note("RTSP can't start: %s" % (e,))
                return False
            s = st["rtsp"]
            st["rtsp_fed"] = 0
            rtsp_where.set_text(
                "%srtsp://%s:%d/\n%dx%d at %d fps%s"
                % ("rtsp://%s.local:%d/\n" % (name, rtsp.PORT) if name else "", ip, rtsp.PORT, s.width, s.height,
                   rtsp.FPS, ", with sound" if s.mic is not None else "")
            )
            return True

        def rtsp_off():
            s, st["rtsp"] = st["rtsp"], None
            if s is not None:
                st["rtsp_stats"] = s.stats()
                s.close()
            st["rtsp_viewers"] = 0
            rtsp_where.set_text("")

        def turned(on):
            st["rtsp_note"] = ""
            if on:
                conf["rtsp"] = True
                keep()
                if not rtsp_on():
                    sw.remove_state(lv.STATE.CHECKED)
                    conf["rtsp"] = False
                    keep()
            else:
                rtsp_off()
                conf["rtsp"] = False
                keep()
            tick()

        sw.add_event_cb(lambda e: turned(sw.has_state(lv.STATE.CHECKED)), lv.EVENT.VALUE_CHANGED, None)
        if conf["rtsp"]:
            sw.add_state(lv.STATE.CHECKED)
            if not rtsp_on():
                sw.remove_state(lv.STATE.CHECKED)
        st["switch"] = sw  # for the console: set its state and send VALUE_CHANGED, as a tap does

    live = ui.label(col, "", ui.small, ui.MUTED)
    live.set_width(rw)

    # -- the stream ---------------------------------------------------------------

    viewers = []  # [connection, the frame it was sent, when that frame started]
    head = (
        b"HTTP/1.0 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary="
        + BOUNDARY.encode()
        + b"\r\nCache-Control: no-store\r\n\r\n"
    )

    def watch(req):
        q = req.args().get("q")
        if q:
            try:
                st["q"] = min(95, max(10, int(q)))
            except ValueError:
                pass
        conn = req.take()
        conn.send(head)
        viewers.append([conn, -1, ticks_ms()])
        st["viewers"] = len(viewers)

    def feed(t=None):
        # Each viewer gets the newest JPEG once the last one has gone; one
        # that can't take a whole frame in FRAME_SECONDS is dropped.
        img, seq = st["jpeg"], st["seq"]
        for v in viewers[:]:
            conn = v[0]
            if conn.out:
                conn.flush()
            if conn.closed:
                viewers.remove(v)
            elif conn.out:
                if ticks_diff(ticks_ms(), v[2]) > FRAME_SECONDS * 1000:
                    st["dropped"] += 1
                    print("security cam: dropped a viewer that couldn't keep up")
                    conn.close()
                    viewers.remove(v)
            elif img is not None and v[1] != seq:
                conn.send(("--%s\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % (BOUNDARY, len(img))).encode())
                conn.send(img)
                conn.send(b"\r\n")
                conn.flush()
                v[1], v[2] = seq, ticks_ms()
                st["sent"] += 1
        st["viewers"] = len(viewers)
        # The next JPEG is wanted once every viewer has taken this one.
        st["taken"] = seq if all(v[1] == seq and not v[0].out for v in viewers) else -1

    # -- the foreground loop: a preview frame, and a JPEG while anyone watches ----

    def loop():
        c = st["cam"]
        if c is None:
            return
        loops = st["loops"] = st.get("loops", 0) + 1
        watched = st["viewers"] > 0
        # The RTSP encoder takes a frame only while someone plays the stream,
        # and only once it has finished the last one.
        s = st["rtsp"]
        if s is not None:
            s.step(c)
            watched = watched or st["rtsp_viewers"] > 0
        # Waiting for a camera frame holds the interpreter, so the sender only
        # runs between captures: with viewers, refresh the panel one loop in
        # four, make a JPEG only once the last one has gone, and yield.
        if not watched or loops % 4 == 0:
            if pv.capture(c):
                pv.show()
        mjpeg = st["viewers"] > 0
        if mjpeg and st.get("taken", -1) == st["seq"] or mjpeg and st["jpeg"] is None:
            img = c.capture_jpeg(st["q"])
            if img:
                st["jpeg"] = img
                st["seq"] += 1
        feed()
        sleep_ms(2)

    def tick(t=None):
        now = ticks_ms()
        dt = ticks_diff(now, st["t0"]) or 1
        n = st["viewers"]
        img = st["jpeg"]
        text = "MJPEG: %d watching%s" % (
            n,
            ""
            if not n
            else ", %.1f fps, %d KB a frame, quality %d" % (st["sent"] * 1000 / dt, len(img) // 1024 if img else 0, st["q"]),
        )
        s = st["rtsp"]
        if s is not None:
            rs = st["rtsp_stats"] = s.stats()
            st["rtsp_viewers"] = rs.get("viewers", 0)
            fed = s.fed - st["rtsp_fed"]
            st["rtsp_fed"] = s.fed
            text += "\nRTSP: %d watching" % rs.get("viewers", 0)
            if rs.get("viewers"):
                text += ", %.1f fps, %d frames lost to slow viewers, %d sound packets lost" % (
                    fed * 1000 / dt, rs.get("drops", 0), rs.get("audio_lost", 0))
                if ticks_diff(now, st["reported"]) >= REPORT_MS:
                    st["reported"] = now
                    print("security cam: rtsp", rs)
        if st["rtsp_note"]:
            text += "\n" + st["rtsp_note"]
        live.set_text(text)
        st["loops"] = 0
        st["sent"] = 0
        st["t0"] = now

    def close():
        st["open"] = False
        if route is not None:
            route.remove()
        for v in viewers:
            v[0].close()
        del viewers[:]
        st["viewers"] = 0
        s, st["rtsp"] = st["rtsp"], None
        if s is not None:
            s.close()  # before the camera: the encoder may be filling from it
        c = st["cam"]
        st["cam"] = None
        if c is not None:
            c.deinit()

    scope.on_close(close)
    scope.every(2000, tick)
    scope.every(20, feed)  # keeps slow viewers' frames moving between captures
    tick()
    status.set_text("%dx%d" % (cw, chh))
    c0 = None
    scope.foreground(loop)
