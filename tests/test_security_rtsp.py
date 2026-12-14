# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Security cam's RTSP switch: H.264 with the microphone, beside MJPEG.

The app runs on a 240 x 240 display with no window, against a stand-in
camera, a stand-in encoder (``castio.Rtsp``) and a stand-in microphone.
Turning the switch on starts the stream and keeps the choice; frames go to
the encoder only while it asks for one; the microphone's sound goes beside
them; turning it off ends the stream and lets the microphone go. Needs LVGL
for CPython; without it the tests skip, loudly, and
``CAMERA_PREVIEW_REQUIRE=1`` makes that a failure.

    python -m unittest tests.test_security_rtsp
"""

import json
import os
import shutil
import sys
import tempfile
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")

try:
    import lvgl as lv
except ImportError as e:
    lv = None
    MISSING = str(e)
else:
    MISSING = ""

SIZE = 240
SKIP = lv is None and not os.environ.get("CAMERA_PREVIEW_REQUIRE")


class Camera:
    """A 1920 x 1080 camera that notes what each capture asked for."""

    def __init__(self):
        self.scaled = []

    def size(self):
        return (1920, 1080, 1920 * 1080 * 2)

    def sensor(self):
        return ("FAKE",)

    def capture_scaled(self, dst, pic_w, pic_h, timeout=1000, **kw):
        self.scaled.append((len(dst), pic_w, pic_h, kw))
        return (pic_w, pic_h)

    def capture_jpeg(self, quality=80, timeout=1000):
        return None

    def exposure(self, v):
        pass

    def reg(self, a, v):
        pass

    def deinit(self):
        pass


class Rtsp:
    """castio.Rtsp: a frame wanted while `wanting`, the sound kept."""

    made = []
    refuse = None  # an OSError for start() to raise: the encoder in use

    def __init__(self, width, height, fps=25, bitrate=0, port=8554, yuv420=True, audio_rate=0):
        self.args = dict(width=width, height=height, fps=fps, port=port, yuv420=yuv420, audio_rate=audio_rate)
        self.frame = bytearray(width * height * 3 // 2)
        self.wanting = False
        self.offers = 0
        self.audio = []
        self.started = self.closed = False
        Rtsp.made.append(self)

    def start(self):
        if Rtsp.refuse is not None:
            raise Rtsp.refuse
        self.started = True

    def buffer(self):
        return self.frame if self.wanting and not self.closed else None

    def offer(self):
        self.offers += 1

    def offer_audio(self, samples):
        self.audio.append(bytes(samples))

    def stats(self):
        return {"viewers": int(self.wanting), "frames": self.offers, "drops": 0, "audio_lost": 0,
                "audio_packets": len(self.audio)}  # fmt: skip

    def close(self):
        self.closed = True


class Mic:
    """boarddev.pcm_in: 20 ms of a quiet ramp each read, until closed."""

    def __init__(self):
        self.is_open = self.closed = False
        self.reads = 0

    def open(self):
        self.is_open = True

    def readinto(self, buf):
        if self.closed:
            raise OSError("closed")
        time.sleep(0.005)
        for i in range(len(buf)):
            buf[i] = i & 0x3F
        self.reads += 1
        return len(buf)

    def stats(self):
        return {"captured": self.reads * 320, "dropped": 0}

    def close(self):
        self.closed = True
        self.is_open = False


class Sound:
    """connections.Sound, handing out `Mic`s (or refusing to)."""

    mics = []
    refuse = None

    def __init__(self, scope, audio, mic=True, speaker=True, latency="low", on_error=None):
        self.audio = audio
        self.speaker = speaker
        self.attached = None

    def open_mic(self):
        if Sound.refuse is not None:
            raise Sound.refuse
        m = Mic()
        Sound.mics.append(m)
        return m

    def attach(self, obj):
        self.attached = obj


class Socket:
    """The MJPEG server's socket: no one ever connects."""

    def __init__(self, *a):
        pass

    def setsockopt(self, *a):
        pass

    def bind(self, addr):
        pass

    def listen(self, n):
        pass

    def settimeout(self, t):
        self.t = t

    def accept(self):
        time.sleep(0.02)
        raise OSError("timed out")

    def close(self):
        pass


def quiet_socket():
    """The socket module, but no server listens on this computer."""
    import socket

    mod = types.ModuleType("socket")
    mod.__dict__.update(socket.__dict__)
    mod.socket = Socket
    return mod


class Scope:
    name = "camera"
    at = "security"
    header = None
    status = None
    launcher = None

    def __init__(self, root, data_dir):
        from appdev import App

        self.app = App.current() or App()
        self.root = root
        self.data_dir = data_dir
        self.size = (SIZE, SIZE)
        self.rect = (0, 0, SIZE, SIZE)
        self.loop = None
        self.closers = []
        self._stores = {}

    def data_dir_of(self, name):
        assert name == "security"
        return self.data_dir

    def store(self, name=None):
        return self._stores.setdefault(name or self.name, {})

    def on_close(self, fn):
        self.closers.append(fn)

    def every(self, ms, fn):
        pass

    def foreground(self, fn):
        self.loop = fn

    def follow(self, role, fn):
        return None


@unittest.skipIf(SKIP, "LVGL missing: %s" % MISSING)
class RtspTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (TESTS, ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)  # lib/ first: tests/appkit would hide the real one
        import _headless

        cls.headless = _headless
        if not lv.is_initialized() or lv.display_get_default() is None:
            _headless.display(SIZE, SIZE)
        from apps.camera import rtsp

        cls.rtsp = rtsp

    def setUp(self):
        Rtsp.made, Rtsp.refuse = [], None
        Sound.mics, Sound.refuse = [], None
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        castio = types.SimpleNamespace(Rtsp=Rtsp)
        saved = (self.rtsp.castio, self.rtsp.connections.Sound)
        self.rtsp.castio, self.rtsp.connections.Sound = castio, Sound
        self.addCleanup(self._restore, saved)

    def _restore(self, saved):
        self.rtsp.castio, self.rtsp.connections.Sound = saved

    def open_app(self, ip="192.0.2.7"):
        """Open Security cam with Wi-Fi at *ip*; the app's module and scope."""
        self.cam = Camera()
        net = types.SimpleNamespace(ip=lambda: ip, hostname=lambda: "cam")
        mods = {
            "board_config": types.SimpleNamespace(display_drv=types.SimpleNamespace(framebuffers=lambda: None)),
            "board_peripherals": types.SimpleNamespace(camera=lambda **kw: self.cam),
            "applibs.app.wifi": net,
            "socket": quiet_socket(),
        }
        saved = {k: sys.modules.get(k) for k in mods}
        sys.modules.update(mods)
        import applibs.app
        from applibs.media import cam as tcam

        saved_net = getattr(applibs.app, "wifi", None)
        applibs.app.wifi = net
        tcam.mount_sd = lambda readonly=True: None
        tcam.unmount_sd = lambda card: None
        import apps.camera as app
        from apps.camera import security
        from omnipython import webserver
        from unittest.mock import patch

        saved_mode = patch.object(security, "net", net)
        saved_mode.start()
        saved_route = patch.object(webserver, "route", lambda path, handler, title:
                                   types.SimpleNamespace(url="http://" + ip + path + "/", remove=lambda: None))
        saved_route.start()
        self.addCleanup(saved_route.stop)
        screen = lv.obj(None)
        lv.screen_load(screen)
        scope = Scope(screen, self.data)
        app.main(scope)
        camera = app.state

        def close():
            for fn in scope.closers:
                fn()
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
            applibs.app.wifi = saved_net
            saved_mode.stop()

        self.addCleanup(close)
        return camera.active, scope

    def flip(self, mode, on):
        self.assertNotEqual(mode.stream is not None, on)
        mode.switch.send_event(lv.EVENT.CLICKED, None)
        mode.app.step()

    def kept(self):
        with open(os.path.join(self.data, "config.json")) as f:
            return json.load(f)["rtsp"]

    def texts(self, obj):
        found = []
        for i in range(obj.get_child_count()):
            child = obj.get_child(i)
            try:
                found.append(lv.label.get_text(child))
            except Exception:
                pass
            found.extend(self.texts(child))
        return found

    def wait_for(self, test, what):
        end = time.time() + 2
        while not test():
            if time.time() > end:
                self.fail("no %s within 2 s" % what)
            time.sleep(0.01)

    def test_turning_rtsp_on_sends_the_camera_and_the_microphone(self):
        app, scope = self.open_app()
        self.assertEqual(Rtsp.made, [], "RTSP starts off")
        self.flip(app, True)
        self.assertTrue(self.kept(), "the switch isn't kept")
        (r,) = Rtsp.made
        self.assertTrue(r.started)
        self.assertEqual(r.args, dict(width=1280, height=720, fps=25, port=8554, yuv420=True, audio_rate=16000))

        for _ in range(3):
            scope.loop()
        self.assertEqual(r.offers, 0, "a frame went with no one watching")
        r.wanting = True
        for _ in range(3):
            scope.loop()
        self.assertEqual(r.offers, 3)
        scaled = [s for s in self.cam.scaled if s[0] == len(r.frame)]
        self.assertEqual(len(scaled), 3)
        self.assertEqual(scaled[0][1:3], (1280, 720))
        self.assertEqual(scaled[0][3]["src_rect"], (320, 180, 1280, 720), "not the camera's middle, 1:1")
        self.assertTrue(scaled[0][3]["yuv420"])

        self.wait_for(lambda: len(r.audio) >= 3, "sound")
        self.assertEqual(len(r.audio[0]), 640, "not 20 ms of 16 kHz mono")
        shown = "\n".join(self.texts(scope.root))
        self.assertIn("rtsp://192.0.2.7:8554/", shown)
        self.assertIn("rtsp://cam.local:8554/", shown)
        self.assertIn(", with sound", shown)

    def test_turning_it_off_ends_the_stream_and_lets_the_microphone_go(self):
        app, scope = self.open_app()
        self.flip(app, True)
        (r,) = Rtsp.made
        (mic,) = Sound.mics
        stream = app.stream
        self.flip(app, False)
        self.assertTrue(r.closed)
        self.assertTrue(mic.closed)
        self.assertEqual(stream._readers, 0, "the microphone's thread outlived the stream")
        self.assertFalse(self.kept())
        self.assertIsNone(app.stream)
        r.wanting = True
        scope.loop()
        self.assertEqual(r.offers, 0)

    def test_a_kept_switch_streams_from_the_start(self):
        with open(os.path.join(self.data, "config.json"), "w") as f:
            json.dump({"rtsp": True}, f)
        app, scope = self.open_app()
        (r,) = Rtsp.made
        self.assertTrue(r.started)
        self.assertTrue(app.switch.has_state(lv.STATE.CHECKED))

    def test_closing_the_app_ends_the_stream(self):
        app, scope = self.open_app()
        self.flip(app, True)
        (r,) = Rtsp.made
        for fn in scope.closers:
            fn()
        scope.closers = []
        self.assertTrue(r.closed)
        self.assertTrue(Sound.mics[0].closed)

    def test_no_microphone_still_sends_the_picture_and_says_why(self):
        Sound.refuse = OSError("no microphone on this board")
        app, scope = self.open_app()
        self.flip(app, True)
        (r,) = Rtsp.made
        r.wanting = True
        scope.loop()
        self.assertEqual(r.offers, 1)
        shown = "\n".join(self.texts(scope.root))
        self.assertIn("No sound: no microphone on this board", shown)
        self.assertNotIn(", with sound", shown)

    def test_an_encoder_in_use_leaves_the_switch_off_and_says_so(self):
        Rtsp.refuse = OSError(16, "EBUSY")
        app, scope = self.open_app()
        self.flip(app, True)
        self.assertFalse(app.switch.has_state(lv.STATE.CHECKED))
        self.assertFalse(self.kept())
        self.assertTrue(Rtsp.made[0].closed, "the half-made encoder wasn't given back")
        self.assertIn("RTSP can't start", "\n".join(self.texts(scope.root)))

    def test_no_switch_without_the_encoder_or_without_wifi(self):
        self.rtsp.castio = None
        app, scope = self.open_app()
        self.assertFalse(hasattr(app, "switch"))
        self.rtsp.castio = types.SimpleNamespace(Rtsp=Rtsp)
        app, scope = self.open_app(ip=None)
        self.assertFalse(hasattr(app, "switch"))

    def test_a_build_without_threads_imports_it_and_offers_no_stream(self):
        name = "apps.camera.rtsp"
        saved = sys.modules.pop(name)
        sys.modules["_thread"], had = None, sys.modules.get("_thread")
        try:
            import apps.camera.rtsp as unthreaded  # raised ImportError before

            unthreaded.castio = types.SimpleNamespace(Rtsp=Rtsp)
            self.assertFalse(unthreaded.available())
        finally:
            sys.modules[name] = saved
            sys.modules["_thread"] = had

    def test_a_smaller_camera_gives_its_middle_at_the_streams_shape(self):
        self.assertEqual(self.rtsp.source(1280, 960, 1280, 720), (0, 120, 1280, 720))
        self.assertEqual(self.rtsp.source(640, 480, 1280, 720), (0, 60, 640, 360))
        self.assertEqual(self.rtsp.pick_size(640, 480), (640, 352))


if __name__ == "__main__":
    unittest.main()
