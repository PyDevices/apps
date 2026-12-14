# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Exercise Camera's modes on a headless panel and through its service APIs."""

import sys

import lvgl as lv
import multimer

from applibs.app import data, foreground, places, wifi
from applibs.app.scope import AppScope
from applibs.app.shell import Shell
from _headless import display, refresh


class Stub:
    def __init__(self, **kw):
        for key, value in kw.items():
            setattr(self, key, value)


class Sensor:
    def __init__(self):
        self.opens = self.closes = self.frames = 0

    def open(self, **kw):
        self.opens += 1
        return self

    def size(self):
        return (1280, 720, 1843200)

    def exposure(self, *args):
        pass

    def reg(self, *args):
        pass

    def capture_scaled(self, buf, w, h, **kw):
        self.frames += 1
        return w, h

    def capture_jpeg(self, q):
        return b"JPEG"

    def deinit(self):
        self.closes += 1


class Detector:
    def __init__(self, path, score):
        self.model = "YOLO11n"

    def detect(self, img):
        return [(10, 10, 20, 20, 0.9, 0)]

    def deinit(self):
        pass


class Encoder:
    ports = set()

    def __init__(self, width, height, port, **kw):
        self.port = port

    def start(self):
        assert self.port not in self.ports, "RTSP port still bound"
        self.ports.add(self.port)

    def stats(self):
        return {}

    def buffer(self):
        return None

    def close(self):
        self.ports.remove(self.port)


class Route:
    active = {}

    def __init__(self, path, handler, title):
        assert path not in self.active, "HTTP route still registered"
        self.path = path
        self.handler = handler
        self.url = "http://192.0.2.7" + path + "/"
        self.active[path] = self

    def remove(self):
        del self.active[self.path]


class Viewer:
    def __init__(self):
        self.out = False
        self.closed = False

    def send(self, data):
        self.out = True
        self.data = data

    def flush(self):
        self.out = False

    def close(self):
        self.closed = True


def _viewer(path, subpath):
    conn = Viewer()
    req = Stub(subpath=subpath, args=lambda: {}, take=lambda: conn, headers={})
    Route.active[path].handler(req)
    return conn


def run(app, folder):
    import omnipython
    from applibs.media import cam

    sensor = Sensor()
    injected = {
        "board_config": Stub(display_drv=Stub(round=False, framebuffers=lambda: None)),
        "board_peripherals": Stub(camera=sensor.open),
        "espdl": None,
        "onnxruntime": None,
        "jpegio": None,
        "socket": None,
        "castio": None,
        "image": Stub(RGB565=1, Image=lambda w, h, fmt, buffer=None: buffer),
        "omnipython.webserver": Stub(route=Route),
    }
    absent = object()
    saved = [(k, sys.modules.get(k, absent)) for k in injected]
    old_web = getattr(omnipython, "webserver", absent)
    ip, hostname, find, photos = wifi.ip, wifi.hostname, places.find, cam.photos
    data.set_root(folder)
    data.makedirs(folder)
    shot = data.join(folder, "IMG_0001.jpg")
    with open(shot, "wb") as f:
        f.write(b"JPEG")
    cam.photos = lambda scope: [("data/IMG_0001.jpg", shot)]
    sys.modules.update(injected)
    omnipython.webserver = injected["omnipython.webserver"]
    wifi.ip, wifi.hostname = lambda: "192.0.2.7", lambda: None
    places.find = lambda kind, name: "/models/" + name

    def launch(shell, at=None):
        scope = AppScope(app, "camera")
        scope.at = at
        shell.prepare(scope)
        camera.main(scope)
        shell.built(scope)
        return scope

    try:
        from apps import camera

        for w, h in ((240, 240), (240, 320), (320, 240), (480, 320), (800, 480), (1024, 600)):
            sensor.opens = sensor.closes = 0
            injected["board_config"].display_drv.round = w == h
            display(w, h)
            la = Stub(home="home", info={"camera": {"bar": "none"}}, request=lambda name: None)
            shell = Shell(la)
            with multimer.hold():
                scope = launch(shell, "photo")
                try:
                    state = camera.state
                    fn = foreground.current()
                    assert len(scope._timers) == 1, "Camera needs one capture timer"
                    assert state.name == "Photo"
                    if w == h:
                        assert not any("apps.camera." + m in sys.modules for m in ("rtsp", "onnxdet", "detect", "model")), "Photo loaded another mode"
                    frames = sensor.frames
                    fn()
                    assert sensor.frames > frames, "Photo needs optional modules"
                    sys.modules["espdl"] = Stub(YOLO11=Detector)
                    import apps.camera.rtsp as rtsp

                    rtsp.castio = Stub(Rtsp=Encoder)
                    if rtsp._thread is None:
                        rtsp._thread = Stub()  # The stand-in has no microphone.
                    audio = rtsp.connections.Sound

                    def silent(*args, **kw):
                        raise OSError("no microphone")

                    rtsp.connections.Sound = silent
                    legacy = data.join(scope.data_dir_of("security"), "config.json")
                    with open(legacy, "w") as f:
                        f.write('{"rtsp":true}')
                    try:
                        for _ in range(2):
                            photo_viewer = Viewer()
                            Route.active["/camera"].handler(Stub(
                                subpath="/photo/data/IMG_0001.jpg", method="GET", take=lambda: photo_viewer,
                            ))
                            state.choose()
                            state.picker.rows[1].send_event(lv.EVENT.CLICKED, None)
                            fn()
                            assert state.name == "Security", "mode picker did not switch"
                            assert photo_viewer.closed
                            assert set(Route.active) == {"/security"}
                            assert Encoder.ports == {8554}
                            security_viewer = _viewer("/security", "/stream")
                            legacy_viewer = _viewer("/security", "/")
                            replies = []
                            Route.active["/security"].handler(Stub(
                                subpath="/", headers={"accept": "text/html"}, args=lambda: {},
                                reply=replies.append,
                            ))
                            assert 'src="stream?q=50"' in replies[0], "Security browser page lost its stream"
                            state.select("Detect")
                            fn()
                            assert state.preview.buf is not None and state.active.found, "Detect needs its own frame"
                            assert not Route.active and security_viewer.closed and legacy_viewer.closed, "HTTP was not released"
                            assert not Encoder.ports, "RTSP port was not released"
                            state.select("Photo")
                            fn()
                            assert set(Route.active) == {"/camera"}
                            assert len(scope._timers) == 1 and foreground.current() is fn, "Capture was armed again"
                            assert sensor.opens == 1 and not sensor.closes, "A mode switch reopened the camera"
                            refresh()
                        state.select("Detect")
                        fn()
                    finally:
                        rtsp.connections.Sound = audio
                finally:
                    scope.close()
                assert not Route.active and not Encoder.ports and sensor.closes == 1
                # Clear the RAM store to distinguish a file-backed mode from a warm restart.
                scope.store("camera").clear()
                scope = launch(shell)
                try:
                    assert camera.state.name == "Detect", "Mode was not kept across restart"
                finally:
                    scope.close()
            if shell.home_button is not None:
                shell.home_button.delete()
            print("    Camera %dx%d passed" % (w, h))
    finally:
        wifi.ip, wifi.hostname, places.find, cam.photos = ip, hostname, find, photos
        for key, value in saved:
            if value is absent:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
        if old_web is absent:
            del omnipython.webserver
        else:
            omnipython.webserver = old_web
        data.set_root(None)
