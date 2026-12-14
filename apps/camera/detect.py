# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Identify COCO objects and draw their boxes on the camera preview."""

import sys

import lvgl as lv
from multimer import ticks_diff, ticks_ms

from applibs.app import data, places, wifi as net
from applibs.media import cam
from applibs.ui import look as ui

from . import model

SCORE = 0.15
LISTED = 8

COCO = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
    "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
    "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
)  # fmt: skip

# A colour per class, from a short wheel: the box on the picture and its line
# in the list share it.
WHEEL = (0xFF5A5A, 0x5AD15A, 0x5A9BFF, 0xFFD24A, 0xD25AFF, 0x4AE0E0, 0xFF9A3C, 0xB4FF5A)

def _rgb565(rgb):
    return ((rgb >> 8) & 0xF800) | ((rgb >> 5) & 0x07E0) | ((rgb >> 3) & 0x001F)


def _model(owner, name):
    places.hold(owner)
    return places.find("models", name)


def _runtime():
    from pygraphics import FrameBuffer, RGB565

    try:
        from espdl import YOLO11
        import image
    except ImportError:
        if not data.desktop():
            raise
        import onnxruntime  # noqa: F401

        from . import onnxdet

        return onnxdet.YOLO11, onnxdet.Frame, FrameBuffer, RGB565, model.ONNX

    def frame(buf, w, h):
        return image.Image(w, h, image.RGB565, buffer=buf)

    return YOLO11, frame, FrameBuffer, RGB565, None


def _missing(err):
    if not data.desktop():
        return "No vision modules: %s. Detect needs espdl, image and pygraphics." % err
    if sys.implementation.name == "micropython":
        return ("No vision modules: %s. Detect on MicroPython needs espdl. "
                "On a computer, CPython runs it with onnxruntime." % err)
    return ("No vision modules: %s. Detect on a computer needs onnxruntime and numpy. "
            'Run pip install "omnipython-apps[detect]", then reopen Detect.' % err)


class Detect:
    def __init__(self, app):
        self.app = app
        self.detector = self.progress = None
        self.found = []
        self.frames = self.ms = 0
        self.t0 = ticks_ms()

    def open(self):
        try:
            self.runtime = _runtime()
        except ImportError as e:
            self.app.message(_missing(e))
            return
        which = self.runtime[-1]
        name = which[0] if which else model.NAME
        path = _model(self, name)
        if path is None:
            self.fetch(name, which)
        else:
            job = getattr(self.app, "model_job", None)
            if job is not None and job["result"] is not None:
                self.app.model_job = None
            self.load(path)

    def fetch(self, name, which):
        app = self.app
        total = which[3] if which else model.BYTES
        if not net.up():
            app.message("No model. Connect to Wi-Fi and reopen Detect to fetch %s (%d KB), or put it in %s."
                        % (name, total // 1024, places.where_text("models")))
            return
        job = getattr(app, "model_job", None)
        if job is None:
            # A download can finish after leaving Detect. It owns its mount,
            # and the worker keeps only its progress and result, never widgets.
            mount = object()
            places.hold(mount, write=True)
            try:
                folder = places.write_folder("models")
                job = {"folder": folder, "done": 0, "result": None}

                def progress(done, total):
                    job["done"] = done

                def finished(path, error):
                    job["result"] = (path, error)

                app.scope.worker.submit(lambda: places.find("models", name) or model.fetch(folder, progress, which=which),
                                        finished, key="camera-model", release=lambda: places.release(mount))
            except Exception as e:
                places.release(mount)
                app.message("The model couldn't start downloading: %s" % e)
                return
            app.model_job = job
        self.progress = ui.label(app.body, "", ui.small, ui.WHITE)
        self.progress.set_width(app.span)
        self.progress.set_pos(app.left, 0)
        self.total = total
        self.show_progress()

    def show_progress(self):
        job = self.app.model_job
        if job["result"] is not None:
            path, error = job["result"]
            self.progress.delete()
            self.progress = self.app.model_job = None
            if error is None:
                self.load(path)
            else:
                self.app.message("The model didn't download: %s" % error)
            return
        self.progress.set_text("Fetching model: %d of %d KB\n%s" %
                               (job["done"] // 1024, self.total // 1024, places.shown(job["folder"])))

    def load(self, path):
        detector, frame, buffer, rgb, _ = self.runtime
        try:
            self.detector = detector(path, score=SCORE)
        except Exception as e:
            self.app.message("The model didn't load: %s" % e)
            return

        app = self.app
        root, w, _ = app.layout(longest=520, details=2 * ui.small.line_height + 5, own=True)
        pv = app.preview
        self.canvas = buffer(pv.buf, pv.w, pv.h, rgb)
        self.image = frame(pv.buf, pv.w, pv.h)
        self.panel = buffer(pv.fb, pv.d.width, pv.d.height, rgb) if pv.fb is not None else None
        self.rows = []
        step = ui.small.line_height + 2
        self.model_name = getattr(self.detector, "model", "YOLO11n")
        if app.side:
            ui.label(root, "%s, 80 COCO classes" % self.model_name, ui.small, ui.ACCENT).set_width(w)
        y = step * 2 if app.side else 0
        root.add_flag(lv.obj.FLAG.SCROLLABLE)
        for i in range(LISTED):
            r = ui.label(root, "", ui.small, ui.WHITE)
            r.set_width(w)
            r.set_pos(0, y + i * step)
            r.set_long_mode(lv.label.LONG_MODE.DOTS)
            self.rows.append(r)
        self.update()

    def update(self):
        app = self.app
        found = sorted(self.found, key=lambda f: -f[4])
        for i, row in enumerate(self.rows):
            if i < len(found):
                cat, score = found[i][5], found[i][4]
                name = COCO[cat] if cat < len(COCO) else "class %d" % cat
                row.set_text("%s  %d%%" % (name, int(score * 100 + 0.5)))
                row.set_style_text_color(lv.color_hex(WHEEL[cat % len(WHEEL)]), 0)
            elif i == 0:
                row.set_text("No objects found")
                row.set_style_text_color(ui.MUTED, 0)
            else:
                row.set_text("")
        now = ticks_ms()
        elapsed = max(1, ticks_diff(now, self.t0))
        fps = self.frames * 1000 / elapsed
        app.note.set_text("%s  %.1f fps" % (self.model_name, fps) if app.round
                          else "%s  |  %.1f fps  |  %d ms" % (self.model_name, fps, self.ms))
        self.frames, self.t0 = 0, now

    def step(self, visible):
        if self.progress is not None:
            self.show_progress()
        pv = self.app.preview
        if not visible or pv is None or not pv.capture(self.app.camera):
            return
        t = ticks_ms()
        self.found = self.detector.detect(self.image)
        self.ms = ticks_diff(ticks_ms(), t)
        for x, y, w, h, score, cat in self.found:
            col = _rgb565(WHEEL[cat % len(WHEEL)])
            for i in range(3):
                if w > 2 * i and h > 2 * i:
                    self.canvas.rect(x + i, y + i, w - 2 * i, h - 2 * i, col)
        if self.panel is None:
            pv.show()
        elif not cam._covered(pv.x, pv.y, pv.w, pv.h):
            self.panel.blit(self.canvas, pv.x, pv.y)
            pv.d.flush_rect(pv.x, pv.y, pv.w, pv.h)
        self.frames += 1
        if ticks_diff(ticks_ms(), self.t0) >= 500:
            self.update()

    def close(self):
        try:
            if self.detector is not None:
                self.detector.deinit()
        finally:
            places.release(self)
