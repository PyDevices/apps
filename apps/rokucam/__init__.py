# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Roku camera: the camera live on a Roku TV, cast by Miracast.

Pick the TV and press Start. The TV shows the camera full screen and
nothing else; the board's screen shows only the controls: Start and Stop,
the TV, the picture's size and frame rate, brightness, night and which way
up, and how the link is doing. The picture never passes through the screen
or through Python on the way: on an ESP32-P4 the camera's scaler writes each
frame straight into the frame the H.264 encoder reads next, and on a
computer ffmpeg reads the camera (the one chosen in Connections) and encodes
it. It casts with ``castdisplay.camcast``.

The TV needs Screen mirroring on (Settings > System > Screen mirroring), and
the first cast may ask on the TV to allow it. A TV in standby is woken.

``config.json`` in its data folder holds the settings, and ``tv``, the
address of the TV picked last: Start casts only to a TV someone picked.
"""

import json
import sys

import lvgl as lv

from applibs.app import data
from applibs.app import net as appnet
from applibs.media import cam, roku as ecp
from applibs.app import wifi as net, settings
from applibs.ui import look as ui
from applibs.time.clock import sleep_ms

CONFIG = "config.json"
SIZES = ((1280, 720), (960, 544), (640, 352))
RATES = (15, 20, 25, 30)
BITRATE = {1280: 4_000_000, 960: 3_000_000, 640: 1_500_000}
DEFAULTS = {"tv": None, "tv_name": None, "size": 0, "fps": 3, "bright": cam.BRIGHT, "light": 0,
            "flip": False, "mirror": False, "name": None}

state = None  # the open app's state, for the console


def _encoder_room(width):
    """(largest free block of internal RAM, what the encoder needs), in bytes.

    The P4's H.264 encoder keeps its reference rows in one block of internal
    RAM, 1,152 bytes for each 16 pixels of width, and nothing else will do.
    On a computer there's no such limit."""
    need = 3 * 16 * 24 * (width // 16) + 128
    try:
        import esp32

        heaps = esp32.idf_heap_info(esp32.HEAP_DATA)
    except (ImportError, AttributeError):
        return need, need
    return max((h[2] for h in heaps if h[0] < 1_000_000), default=0), need


def _save(scope, conf):
    """Keep the settings for next time. Not while a cast runs: a flash write
    stalls the stream on a board."""
    try:
        with open(data.join(scope.data_dir, CONFIG), "w") as f:
            json.dump({k: conf[k] for k in DEFAULTS}, f)
    except OSError as e:
        print("rokucam: couldn't keep the settings:", e)


def main(scope):
    global state
    board = sys.implementation.name != "cpython"
    try:
        appnet.sockets()
    except ImportError as e:
        # A browser page: no SSDP to find a TV, and no server for it to read the stream from.
        ui.missing(scope, "no sockets", "Roku camera finds TVs with SSDP and serves them the picture over the "
                   "network, and this Python has no sockets: %s. Run it on a board with Wi-Fi or on a computer." % (e,))
        return
    try:
        from castdisplay import camcast
    except (ImportError, RuntimeError) as e:
        # On a board the cast is castio's (an ESP32-P4's encoder); on a
        # computer, ffmpeg's. Anything else has no stream to send.
        ui.missing(scope, "missing: castio", "Roku camera needs an ESP32-P4 with castio, or a computer "
                   "with ffmpeg, to encode the picture: %s." % (e,))
        return

    conf = settings.config(scope, DEFAULTS)
    status = ui.status(scope)
    root = scope.root
    W, H = scope.size
    narrow = W < 400
    f_body = ui.small if narrow else ui.font
    f_big = ui.font if narrow else ui.big
    pad = 4 if narrow else 12
    st = state = {"tvs": [], "cast": None, "camera": None, "dirty": False, "error": None}

    col = lv.obj(root)
    ui.plain(col)
    col.add_flag(lv.obj.FLAG.SCROLLABLE)
    col.set_size(W, H)
    col.set_pos(0, 0)
    col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    col.set_style_pad_all(pad, 0)
    col.set_style_pad_row(pad, 0)

    go_b, go_l = ui.button(col, lv.SYMBOL.PLAY + "  Start", lambda: toggle(), h=40 if narrow else 72, font=f_big,
                           color=ui.ACCENT)
    go_b.set_width(lv.pct(100))
    link = ui.label(col, "", f_body, ui.WHITE)
    link.set_width(lv.pct(100))
    link.set_long_mode(lv.label.LONG_MODE.WRAP)

    def row(text):
        r = lv.obj(col)
        ui.plain(r)
        r.set_size(lv.pct(100), lv.SIZE_CONTENT)
        r.set_flex_flow(lv.FLEX_FLOW.ROW)
        r.set_flex_align(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        ui.label(r, text, f_body, ui.MUTED)
        return r

    def dropdown(text, options, selected, changed):
        dd = lv.dropdown(row(text))
        dd.set_style_text_font(f_body, 0)
        dd.set_width(lv.pct(62))
        dd.set_options(options)
        if selected is not None:
            dd.set_selected(selected)
        dd.add_event_cb(lambda e: changed(dd.get_selected()), lv.EVENT.VALUE_CHANGED, None)
        return dd

    def switch(text, on, changed):
        sw = lv.switch(row(text))
        if on:
            sw.add_state(lv.STATE.CHECKED)
        sw.add_event_cb(lambda e: changed(sw.has_state(lv.STATE.CHECKED)), lv.EVENT.VALUE_CHANGED, None)
        return sw

    # -- the settings ------------------------------------------------------------

    def changed(key, value, restart=False, live=None):
        conf[key] = value
        st["dirty"] = True
        if st["cast"] is None:
            keep()
        elif restart:
            stop(quiet=True)
            start()
        elif live is not None:
            live()

    def keep():
        if st["dirty"] and st["cast"] is None:
            _save(scope, conf)
            st["dirty"] = False

    def pick_tv(i):
        if not st["tvs"]:
            look()
            return
        if tv_dd.get_option_count() > len(st["tvs"]):
            i -= 1  # the list leads with "Choose a TV" until one is picked
            if i < 0:
                return
        choose(st["tvs"][i])

    def choose(t):
        conf["tv_name"] = t["name"]
        changed("tv", t["host"], restart=st["cast"] is not None)
        show_tvs()

    def choose_host(host):
        for t in st["tvs"]:
            if t["host"] == host:
                choose(t)
                return True
        return False

    tv_dd = dropdown("TV", "looking for Rokus...", None, pick_tv)
    dropdown("Size", "\n".join("%d x %d" % s for s in SIZES), conf["size"] % len(SIZES),
                       lambda i: changed("size", i, restart=True))
    dropdown("Frame rate", "\n".join("%d fps" % r for r in RATES), conf["fps"] % len(RATES),
                      lambda i: changed("fps", i, restart=True))

    def controls():
        c = st["camera"]
        if c is not None:
            cam.apply_controls(c, conf)

    def turned():
        c = st["cast"]
        if c is None:
            return
        if board:
            c.set_turn(conf["flip"], conf["mirror"])
        else:  # ffmpeg turns the picture: a new session
            stop(quiet=True)
            start()

    if board:
        bright = lv.slider(row("Brightness"))
        bright.set_width(lv.pct(55))
        bright.set_range(10, 90)
        bright.set_value(conf["bright"], False)
        bright.add_event_cb(lambda e: changed("bright", bright.get_value(), live=controls), lv.EVENT.RELEASED, None)
        switch("Night", conf["light"], lambda on: changed("light", 1 if on else 0, live=controls))
    switch("Upside down", conf["flip"], lambda on: changed("flip", on, live=turned))
    switch("Mirror", conf["mirror"], lambda on: changed("mirror", on, live=turned))

    # -- the TVs -----------------------------------------------------------------

    def show_tvs():
        tvs = st["tvs"]
        if not tvs:
            tv_dd.set_options("no Roku found: tap to look again")
            return
        names = ["%s (%s)" % (t["name"], t["host"].rsplit(".", 1)[-1]) for t in tvs]
        i = ecp.pick(tvs, None, conf["tv"]) if conf["tv"] else None
        if i is not None and tvs[i]["host"] != conf["tv"]:
            i = None
        if i is None:
            # Nothing is cast to a TV nobody picked.
            tv_dd.set_options("\n".join(["Choose a TV"] + names))
            tv_dd.set_selected(0)
            return
        tv_dd.set_options("\n".join(names))
        tv_dd.set_selected(i)

    def look():
        link.set_text("Looking for Rokus...")

        def done(value, error):
            if error is not None:
                link.set_text("Couldn't look for Rokus: %s" % (error,))
                st["tvs"] = []
            else:
                st["tvs"] = value
                say()
            show_tvs()

        scope.worker.submit(ecp.discover, done, key="discover")

    # -- the cast ----------------------------------------------------------------

    def open_camera():
        if board:
            c = cam.open_camera({"flip": False, "mirror": False})  # turned in the scaler instead
            cam.apply_controls(c, conf)
            st["camera"] = c
            return c
        import hostcamera

        return hostcamera.ffmpeg_input(hostcamera.device(), size=(1280, 720), fps=RATES[conf["fps"] % len(RATES)])

    def start():
        host = conf["tv"]
        if not host:
            link.set_text("Choose a TV first.")
            return
        w, h = SIZES[conf["size"] % len(SIZES)]
        have, need = _encoder_room(w)
        if have < need:
            link.set_text("The video encoder needs %d KB of internal memory in one piece, and the biggest "
                          "free piece is %d KB. Restart the board, then start." % (need // 1024, have // 1024))
            return
        keep()
        try:
            ecp.keypress(host, "PowerOn")  # wakes one in standby; one that's on ignores it
        except OSError:
            pass
        try:
            camera = open_camera()
            st["cast"] = camcast.CameraCast(host, camera, w, h, fps=RATES[conf["fps"] % len(RATES)],
                                            bitrate=BITRATE[w], flip=conf["flip"], mirror=conf["mirror"],
                                            name=conf["name"] or None, log=print)
        except Exception as e:
            close_camera()
            st["error"] = str(e)
            link.set_text("Couldn't start: %s" % (e,))
            return
        st["error"] = None
        go_l.set_text(lv.SYMBOL.STOP + "  Stop")
        go_b.set_style_bg_color(ui.BAD, 0)
        if board:
            scope.foreground(frame)
        say()

    def frame():
        c = st["cast"]
        if c is not None and not c.step(timeout=60):
            sleep_ms(3)  # the encoder still has the last frame, or the TV isn't playing yet

    def close_camera():
        c, st["camera"] = st["camera"], None
        if c is not None:
            c.deinit()

    def stop(quiet=False):
        if board:
            scope.foreground(None)
        c, st["cast"] = st["cast"], None
        if c is not None:
            try:
                c.close()
            except Exception as e:
                print("rokucam: close:", e)
        close_camera()
        go_l.set_text(lv.SYMBOL.PLAY + "  Start")
        go_b.set_style_bg_color(ui.ACCENT, 0)
        if not quiet:
            keep()
            link.set_text("Stopped.")

    def toggle():
        if st["cast"] is not None:
            stop()
        else:
            start()

    def tv_name():
        return conf["tv_name"] or conf["tv"] or "the TV"

    def say(t=None):
        c = st["cast"]
        if c is None:
            if st["error"] is None and t is None:
                n = len(st["tvs"])
                link.set_text("%d Roku%s found. %s" % (n, "" if n == 1 else "s",
                              "Press Start." if conf["tv"] else "Choose a TV, then press Start."))
            return
        s = c.stats()
        w, h = c.width, c.height
        if s["playing"]:
            link.set_text("Casting to %s\n%d x %d, %.1f fps" % (tv_name(), w, h, s["fps"]))
            status.set_text("%.0f fps" % s["fps"])
        elif s["sessions"] > 1 and c.result:
            link.set_text("%s didn't answer (%s): trying again..." % (tv_name(), c.result))
        else:
            link.set_text("Connecting to %s..." % tv_name())

    def close():
        if st["cast"] is not None:
            stop()

    st["start"], st["stop"], st["choose"] = start, stop, choose_host  # for the console
    scope.on_close(close)
    scope.every(1000, say)

    def setup(t):
        if not net.up():
            link.set_text("Waiting for Wi-Fi (set it up in System if it never comes).")
            return
        if t is not None:
            t.deinit()
        rssi = net.rssi()
        status.set_text("Wi-Fi %s dBm" % rssi if rssi else "Wi-Fi up")
        look()

    if net.up():
        setup(None)
    else:
        scope.every(500, setup)
