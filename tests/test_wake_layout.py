# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Wake word's screen on a 160x128 display (the P4 board's 1.8 inch panel)
and a few larger ones: every label that shows lies inside the screen, and
no label is a column of single letters.

Runs in a child process on CPython with LVGL and no window; it skips where
LVGL or an omnipython checkout (``OMNIPYTHON_LIB``, or one beside this
repository) isn't there.
"""

from pathlib import Path
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent

CHILD = r"""
import os, sys, types
root = %(root)r
omni = %(omni)r
sys.path[:0] = [root + "/lib", root + "/tests", omni + "/packages/endpointkit", omni + "/packages/icons", omni + "/lib", omni + "/utils", root]
os.environ["APPKIT_DATA"] = %(data)r
import lvgl as lv
import _headless
W, H = %(w)d, %(h)d
sys.modules["board_config"] = types.SimpleNamespace(display_drv=type("D", (), {"round": False})())
for name in ("audioanalysis", "tflite"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["boarddev"] = types.SimpleNamespace(pcm_in=None, env_int=lambda name, default: default)
_headless.display(W, H)
_headless.pointer()
import endpointkit
from endpointkit import fake
from appdev import App
from applibs.app import connections, launcher as L
from applibs.app import boardshell as touch

connections.register = lambda registry=None: []
fake.bench(endpointkit.registry, delay=1)
import apps.wake as wake

class Model:
    probability = 0.0
    def reset(self): pass
    def feed(self, *a): return False
class Mic:
    def open(self): pass
    def close(self): pass
    def readinto(self, buf): return 0
class Fd:
    rate = 16000
    def push(self, m): return []
wake._load_model = lambda: Model()
if wake.feed is None:  # this Python has no scipy for the filter
    wake.feed = types.SimpleNamespace(MODEL_RATE=16000)
wake.feed.open_input = lambda *a: (Mic(), Fd())

la = L.Launcher(App.current() or App())
la.scan(root + "/apps")
la.home = "home"
la.shell = touch.TouchShell(la)
la.boot("wake")
for _ in range(60):
    _headless.advance(20)
_headless.refresh()

def walk(obj):
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        yield c
        yield from walk(c)

bad = []
for c in walk(lv.screen_active()):
    if not c.check_type(lv.label_class) or not c.get_text():
        continue
    shown, o = True, c
    while o is not None:
        shown = shown and not o.has_flag(lv.obj.FLAG.HIDDEN)
        o = o.get_parent()
    if not shown:
        continue
    c.update_layout()
    a = lv.area_t()
    c.get_coords(a)
    text = c.get_text()
    if a.x1 < 0 or a.y1 < 0 or a.x2 >= W or a.y2 >= H:
        bad.append("%%r is outside the screen: %%d,%%d to %%d,%%d" %% (text, a.x1, a.y1, a.x2, a.y2))
    if len(text) > 6 and a.x2 - a.x1 < 40:
        bad.append("%%r is only %%d px wide" %% (text, a.x2 - a.x1))
print("\n".join(bad))
os._exit(1 if bad else 0)
"""


def _run(w, h):
    omni = os.environ.get("OMNIPYTHON_LIB")
    omni = str(Path(omni).parent) if omni else str(ROOT.parent / "omnipython")
    if not (Path(omni) / "lib" / "appdev").is_dir():
        raise unittest.SkipTest("no omnipython checkout")
    import tempfile

    with tempfile.TemporaryDirectory() as data:
        code = CHILD % {"root": str(ROOT), "omni": omni, "data": data, "w": w, "h": h}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    if "No module named" in r.stderr:
        raise unittest.SkipTest(r.stderr.strip().splitlines()[-1])
    return r


class WakeLayoutTest(unittest.TestCase):
    def test_every_label_fits_on_each_screen(self):
        for w, h in ((160, 128), (240, 240), (320, 240), (480, 320), (800, 480)):
            with self.subTest(size="%dx%d" % (w, h)):
                r = _run(w, h)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
