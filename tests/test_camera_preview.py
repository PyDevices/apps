# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Camera, Detect and Security cam show the camera's picture on any panel.

A board whose display is on a bus (the ESP32-P4X-EYE's SPI ST7789) has no
framebuffer, and a panel with one (an RGB or DSI panel) takes each frame
straight into it. All three modes run here on a 240 x 240 display with no window,
against a stand-in camera that paints every frame red, and the red has to
reach the screen. Needs LVGL and pygraphics for CPython; without them the
tests skip, loudly, and ``CAMERA_PREVIEW_REQUIRE=1`` makes that a failure.

    python -m unittest tests.test_camera_preview
"""

import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")

try:
    import lvgl as lv
    import pygraphics  # noqa: F401  (Detect draws its boxes with it)
except ImportError as e:
    lv = None
    MISSING = str(e)
else:
    MISSING = ""

SIZE = 240
RED = 0xF800
SKIP = lv is None and not os.environ.get("CAMERA_PREVIEW_REQUIRE")


class FakeCamera:
    """Every frame is red, scaled into the block it is asked for."""

    def __init__(self):
        self.frames = 0

    def size(self):
        return (1920, 1080, 1920 * 1080 * 2)

    def sensor(self):
        return ("FAKE",)

    def capture_scaled(self, dst, pic_w, pic_h, *, x=0, y=0, w=0, h=0, timeout=1000, **kw):
        w = w or pic_w - x
        h = h or pic_h - y
        px = RED.to_bytes(2, "little") * w
        for row in range(y, y + h):
            o = (row * pic_w + x) * 2
            dst[o : o + w * 2] = px
        self.frames += 1
        return (w, h)

    def capture_jpeg(self, quality=80, timeout=1000):
        return None

    def exposure(self, v):
        pass

    def reg(self, a, v):
        pass

    def deinit(self):
        pass


class BusDisplay:
    """A panel on a bus: no framebuffer."""

    width = height = SIZE

    def framebuffers(self):
        return None


class PanelDisplay:
    """A panel with a framebuffer of its own, presented by `flush_rect`."""

    width = height = SIZE

    def __init__(self):
        self.fb = bytearray(SIZE * SIZE * 2)
        self.flushed = []

    def framebuffers(self):
        return (self.fb, None, len(self.fb), SIZE * 2)

    def flush_rect(self, x, y, w, h):
        self.flushed.append((x, y, w, h))


class Scope:
    name = "camera"
    header = None
    status = None
    launcher = None

    def __init__(self, root, at, data_dir):
        self.root, self.at, self.data_dir = root, at, data_dir
        self.size = (SIZE, SIZE)
        self.rect = (0, 0, SIZE, SIZE)
        self.loop = None
        self._stores = {}

    def store(self, name=None):
        return self._stores.setdefault(name or self.name, {})

    def on_close(self, fn):
        pass

    def every(self, ms, fn):
        pass

    def follow(self, kind, fn):
        return []

    def foreground(self, fn):
        self.loop = fn


class Yolo:
    def __init__(self, path, score=0.15):
        pass

    def detect(self, img):
        return [(10, 10, 40, 30, 0.9, 0)]

    def deinit(self):
        pass


@unittest.skipIf(SKIP, "LVGL or pygraphics missing: %s" % MISSING)
class PreviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (TESTS, ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)  # lib/ first: tests/appkit would hide the real one
        import _headless

        cls.headless = _headless
        cls.frame = _headless.display(SIZE, SIZE)

    def run_app(self, name, display, extra=None, loop=True):
        """Open app *name* on *display*, run three frames and draw the screen."""
        cam = FakeCamera()
        net = types.SimpleNamespace(ip=lambda: None, hostname=lambda: None)
        mods = {
            "board_config": types.SimpleNamespace(display_drv=display),
            "board_peripherals": types.SimpleNamespace(camera=lambda **kw: cam),
            "applibs.app.wifi": net,
        }
        mods.update(extra or {})
        saved = {k: sys.modules.get(k) for k in mods}
        sys.modules.update(mods)
        try:
            from applibs.app import places
            from apps.camera import photo, security
            from unittest.mock import patch
            import apps.camera as app

            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            for mock in (
                patch.object(photo, "net", net),
                patch.object(security, "net", net),
                patch.object(places, "find", lambda kind, name: "/models/" + name),
                patch.object(places, "write_folder", lambda kind: temp.name),
            ):
                mock.start()
                self.addCleanup(mock.stop)
            screen = self.screen = lv.obj(None)
            lv.screen_load(screen)
            scope = Scope(screen, "photo" if name == "camera" else name, temp.name)
            app.main(scope)
            self.addCleanup(app.state.close)
            self.preview = app.state.preview
            if not loop:
                self.headless.refresh()
                return cam
            self.assertIsNotNone(scope.loop, "%s stopped before its preview started" % name)
            for _ in range(3):
                scope.loop()
            self.headless.refresh()
            return cam
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def red_on_screen(self):
        px = RED.to_bytes(2, "little")
        f = self.frame
        return sum(1 for i in range(0, len(f), 2) if f[i : i + 2] == px)

    def test_camera_on_a_panel_with_no_framebuffer_shows_the_picture(self):
        cam = self.run_app("camera", BusDisplay())
        self.assertEqual(cam.frames, 3)
        # The picture takes the width of a 240 x 240 screen: 200 x 100 at least.
        self.assertGreater(self.red_on_screen(), self.preview.w * self.preview.h // 2)

    def test_camera_on_a_framebuffer_panel_writes_the_panel_and_presents_it(self):
        d = PanelDisplay()
        self.run_app("camera", d)
        self.assertEqual(len(d.flushed), 3)
        x, y, w, h = d.flushed[0]
        o = ((y + h // 2) * SIZE + x + w // 2) * 2
        self.assertEqual(bytes(d.fb[o : o + 2]), RED.to_bytes(2, "little"))

    def test_camera_on_a_framebuffer_panel_leaves_the_top_layer_alone(self):
        # The Connections picker opens on LVGL's top layer over the whole
        # screen. A frame written to the panel under it would draw over it.
        cover = lv.obj(lv.layer_top())
        cover.set_size(SIZE, SIZE)
        lv.refr_now(None)
        try:
            d = PanelDisplay()
            cam = self.run_app("camera", d)
            self.assertEqual(cam.frames, 0)
            self.assertEqual(d.flushed, [])
            cover.add_flag(lv.obj.FLAG.HIDDEN)
            cam = self.run_app("camera", d)
            self.assertEqual(cam.frames, 3)
        finally:
            cover.delete()

    def test_a_photo_that_wont_fit_says_where_is_full(self):
        import errno

        from apps.camera import photo

        self.assertEqual(photo._why(OSError(errno.ENOSPC, "ENOSPC"), "/photos/IMG_0001.jpg"), "/photos is full")
        self.assertIn("EIO", photo._why(OSError(errno.EIO, "EIO"), "/sd/photos/IMG_0001.jpg"))

    def test_security_on_a_panel_with_no_framebuffer_shows_the_picture(self):
        cam = self.run_app("security", BusDisplay())
        self.assertEqual(cam.frames, 3)
        self.assertGreater(self.red_on_screen(), self.preview.w * self.preview.h // 2)

    def detect_modules(self):
        image = types.SimpleNamespace(RGB565=1, Image=lambda w, h, fmt, buffer=None: buffer)
        return {"espdl": types.SimpleNamespace(YOLO11=Yolo), "image": image}

    def test_detect_on_a_panel_with_no_framebuffer_shows_the_picture(self):
        cam = self.run_app("detect", BusDisplay(), self.detect_modules())
        self.assertEqual(cam.frames, 3)
        self.assertGreater(self.red_on_screen(), self.preview.w * self.preview.h // 2)

    def test_detect_on_a_framebuffer_panel_copies_the_frame_in_and_presents_it(self):
        d = PanelDisplay()
        self.run_app("detect", d, self.detect_modules())
        self.assertEqual(len(d.flushed), 3)
        x, y, w, h = d.flushed[0]
        o = ((y + h - 2) * SIZE + x + w - 2) * 2  # clear of the stand-in's box
        self.assertEqual(bytes(d.fb[o : o + 2]), RED.to_bytes(2, "little"))

    def texts(self, obj=None):
        obj = self.screen if obj is None else obj
        found = []
        for i in range(obj.get_child_count()):
            child = obj.get_child(i)
            try:
                found.append(lv.label.get_text(child))
            except Exception:
                pass
            found.extend(self.texts(child))
        return found

    # The status line is cut short on a small screen: its start names the model.
    def test_detect_names_the_model_a_board_runs(self):
        self.run_app("detect", BusDisplay(), self.detect_modules())
        self.assertTrue(any(t.startswith("YOLO11") for t in self.texts()), self.texts())

    def test_detect_names_the_model_a_page_runs(self):
        class PageYolo(Yolo):
            model = "YOLOX-nano"

        mods = self.detect_modules()
        mods["espdl"] = types.SimpleNamespace(YOLO11=PageYolo)
        self.run_app("detect", BusDisplay(), mods)
        texts = self.texts()
        self.assertTrue(any(t.startswith("YOLOX-") for t in texts), texts)
        self.assertFalse(any(t.startswith("YOLO11") for t in texts), texts)

    def onnx_modules(self):
        """No espdl, and an onnxruntime whose model sees one person in the corner."""
        import numpy as np

        out = np.zeros((3549, 85), dtype=np.float32)
        out[:, 2:4] = -9  # tiny boxes, below the 1 pixel floor
        out[0, :4] = (2.5, 3, np.log(5), np.log(5))  # the 8-pixel cell (0, 0): 40 x 40 on the 416 picture
        out[0, 4] = 0.9
        out[0, 5] = 0.9  # class 0, person

        class Session:
            def __init__(self, path, providers=None):
                self.path = path

            def get_inputs(self):
                return [types.SimpleNamespace(name="images")]

            def run(self, names, feed):
                assert feed["images"].shape == (1, 3, 416, 416)
                return [out[None]]

        ort = types.SimpleNamespace(InferenceSession=Session)
        return {"espdl": None, "image": None, "onnxruntime": ort}

    def test_detect_on_a_computer_without_espdl_runs_yolox_through_onnxruntime(self):
        d = PanelDisplay()
        self.run_app("detect", d, self.onnx_modules())
        self.assertEqual(len(d.flushed), 3)
        texts = self.texts()
        self.assertTrue(any(t.startswith("YOLOX-") for t in texts), texts)  # cut short on 240 pixels
        found = sys.modules["apps.camera"].state.active.found
        self.assertEqual([(f[5], round(f[4], 2)) for f in found], [(0, 0.81)])

    def test_detect_without_onnxruntime_gives_the_pip_line(self):
        mods = self.onnx_modules()
        mods["onnxruntime"] = None  # an import of None raises ImportError
        self.run_app("detect", BusDisplay(), mods, loop=False)
        text = " ".join(self.texts())
        self.assertIn("omnipython-apps[detect]", text)

    def test_a_missing_camera_is_tried_once_and_again_on_a_tap_or_a_new_choice(self):
        from unittest import mock

        tries = []

        def none(opts):
            tries.append(1)
            raise OSError("no camera")

        with mock.patch("applibs.media.cam.open_camera", none):
            self.run_app("camera", BusDisplay())
            state = sys.modules["apps.camera"].state
            self.assertEqual(len(tries), 1)
            self.assertIn("Tap here to try again", " ".join(self.texts()))
            state.body.get_child(0).send_event(lv.EVENT.CLICKED, None)
            state.step()
            state.step()
            self.assertEqual(len(tries), 2)
        with mock.patch("applibs.media.cam.open_camera", lambda opts: FakeCamera()):
            state._reopen()  # what a change in Connections calls
            state.step()
        self.assertIsNotNone(state.active)

    def test_a_mode_that_fails_to_open_leaves_the_picker_working_and_isnt_saved(self):
        from unittest import mock

        from apps.camera import detect

        with mock.patch.object(detect.Detect, "open", side_effect=MemoryError("no room")):
            self.run_app("detect", BusDisplay(), self.detect_modules())
            state = sys.modules["apps.camera"].state
            self.assertIn("Detect didn't open: no room", " ".join(self.texts()))
            self.assertFalse(os.path.exists(os.path.join(state.scope.data_dir, "config.json")))
        state.select("Photo")
        state.step()
        self.assertEqual(state.name, "Photo")
        self.assertIsNotNone(state.active)

    def test_detect_on_desktop_micropython_says_it_needs_espdl_not_a_pip_line(self):
        from unittest import mock

        mods = self.onnx_modules()
        mods["onnxruntime"] = None
        with mock.patch.object(sys.implementation, "name", "micropython", create=True):
            self.run_app("detect", BusDisplay(), mods, loop=False)
        text = " ".join(self.texts())
        self.assertIn("MicroPython", text)
        self.assertNotIn("pip", text)

    def test_no_camera_in_a_browser_points_at_the_browser_and_connections(self):
        from unittest import mock

        from applibs.media import cam as tcam

        with mock.patch.object(sys, "platform", "webassembly"):
            text = tcam.no_camera_text(OSError("the browser found no camera"), "Video Camera")
        self.assertIn("the browser found no camera", text)
        self.assertIn("Connections", text)
        self.assertNotIn("CSI", text)

    def test_no_camera_on_a_computer_points_at_connections_not_the_csi_port(self):
        from unittest import mock

        from applibs.media import cam as tcam

        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(sys.implementation, "name", "cpython"):
            text = tcam.no_camera_text(OSError("No camera found"), "Video Camera")
            port = tcam.no_camera_text(tcam.NoCameraPort("no camera role"), "Video Camera")
        self.assertIn("Connections", text)
        self.assertNotIn("CSI", text)
        self.assertNotIn("CSI", port)


if __name__ == "__main__":
    unittest.main()
