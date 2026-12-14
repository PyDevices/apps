# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Object detection's labels don't overlap one another at any screen size,
the status line and the "Seeing" header in particular (an app with the whole
screen to itself, as in the all-apps browser page).

Runs in a child process on CPython with LVGL and pygraphics and no window,
against a stand-in camera and detector; it skips where they aren't there.
"""

from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent

CHILD = r"""
import sys, types
root = %(root)r
sys.path[:0] = [root + "/lib", root + "/tests", root]
import lvgl as lv
import pygraphics  # noqa: F401
import _headless
W, H = %(w)d, %(h)d
_headless.display(W, H)

class Cam:
    def size(self): return (1920, 1080, 1920 * 1080 * 2)
    def sensor(self): return ("FAKE",)
    def capture_scaled(self, dst, pic_w, pic_h, *, x=0, y=0, w=0, h=0, timeout=1000, **kw):
        return (w or pic_w - x, h or pic_h - y)
    def capture_jpeg(self, quality=80, timeout=1000): return None
    def exposure(self, v): pass
    def reg(self, a, v): pass
    def deinit(self): pass

class Yolo:
    model = "YOLO11n"
    def __init__(self, path, score=0.15): pass
    def detect(self, img): return [(10, 10, 40, 30, 0.9, 0)]
    def deinit(self): pass

net = types.SimpleNamespace(ip=lambda: None, hostname=lambda: None)
cam = Cam()
sys.modules.update({
    "board_config": types.SimpleNamespace(display_drv=types.SimpleNamespace(width=W, height=H, framebuffers=lambda: None)),
    "board_peripherals": types.SimpleNamespace(camera=lambda **kw: cam),
    "applibs.app.wifi": net,
    "espdl": types.SimpleNamespace(YOLO11=Yolo),
    "image": types.SimpleNamespace(RGB565=1, Image=lambda w, h, fmt, buffer=None: buffer),
})
import applibs.app
from applibs.media import cam as tcam
applibs.app.wifi = net
tcam.mount_sd = lambda readonly=True: None
tcam.unmount_sd = lambda card: None
import os, tempfile
from apps import camera
from apps.camera import detect
detect._model = lambda scope, name: "/models/" + name

class Scope:
    name = "camera"
    at = "detect"
    data_dir = tempfile.mkdtemp()
    header = status = launcher = None
    loop = None
    def __init__(self, root):
        self.root, self.size, self.rect = root, (W, H), (0, 0, W, H)
    def store(self, name): return {}
    def on_close(self, fn): pass
    def follow(self, kind, fn): return []
    def every(self, ms, fn): pass
    def foreground(self, fn): self.loop = fn

screen = lv.obj(None)
lv.screen_load(screen)
scope = Scope(screen)
camera.main(scope)
for _ in range(3):
    scope.loop()
_headless.refresh()

def walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        yield c
        yield from walk(c)

boxes = []
for c in walk(screen):
    if c.check_type(lv.label_class) and c.get_text():
        c.update_layout()
        a = lv.area_t()
        c.get_coords(a)
        # Where the words are, not the label's whole box.
        size = lv.point_t()
        lv.text_get_size(size, c.get_text(), c.get_style_text_font(0), 0, 0, 10000, lv.TEXT_FLAG.NONE)
        tw = min(size.x, a.x2 - a.x1)
        align = c.get_style_text_align(0)
        x1 = a.x2 - tw if align == lv.TEXT_ALIGN.RIGHT else (a.x1 + a.x2 - tw) // 2 if align == lv.TEXT_ALIGN.CENTER else a.x1
        boxes.append((c.get_text(), x1, a.y1, x1 + tw, a.y2))
bad = []
for i, (t, x1, y1, x2, y2) in enumerate(boxes):
    for u, a1, b1, a2, b2 in boxes[i + 1:]:
        if x1 < a2 and a1 < x2 and y1 < b2 and b1 < y2:
            bad.append("%%r overlaps %%r" %% (t, u))
print("\n".join(bad))
print(boxes)
sys.stdout.flush()
import os
os._exit(1 if bad else 0)
"""


class DetectLayoutTest(unittest.TestCase):
    def test_no_two_labels_overlap(self):
        for w, h in ((1024, 600), (800, 480), (480, 320), (320, 240), (240, 320), (240, 240)):
            with self.subTest(size="%dx%d" % (w, h)):
                code = CHILD % {"root": str(ROOT), "w": w, "h": h}
                r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
                if "No module named" in r.stderr:
                    self.skipTest(r.stderr.strip().splitlines()[-1])
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
