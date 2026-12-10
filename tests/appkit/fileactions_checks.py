# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""`applibs.app.fileactions` on real LVGL with no window: the actions an app offers
on a file it holds.

    python tests/appkit/fileactions_checks.py
    micropython tests/appkit/fileactions_checks.py

Two actions are registered, one taking photos and one taking anything; an
app's button over a photo and a song is tapped with a pointer, and each check
reads what the menu lists and what ran. ``FILEACTIONS_PLANT=<name>`` breaks
it one way, and the checks must then fail. Exits 1 if a check fails, 2 if
LVGL isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
sys.path[:0] = [_join(_ROOT, "lib"), _TESTS]

try:
    import lvgl as lv
except ImportError as e:
    print("can't run the file action checks:", e)
    sys.exit(2)

import _headless
from applibs.app import fileactions as F

FAILS = []
COUNT = [0]


def check(cond, what):
    COUNT[0] += 1
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


PLANT = os.getenv("FILEACTIONS_PLANT")
if PLANT == "takes_everything":
    F.actions = lambda path: [(label, run) for label, test, run in F._actions]
elif PLANT == "registers_twice":
    def _twice(label, test, run):
        F._actions.append((label, test, run))
        F._tell()
    F.register = _twice
elif PLANT == "deaf_button":
    F.listen = lambda cb: cb
elif PLANT == "keeps_listening":
    F.unlisten = lambda cb: None
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)
if PLANT:
    print("PLANTED", PLANT)

SW, SH = 480, 320


def centre(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return (a.x1 + a.x2) // 2, (a.y1 + a.y2) // 2


def tap(obj):
    x, y = centre(obj)
    _headless.touch(x, y, True, 50)
    _headless.touch(x, y, False, 50)


def labels(obj):
    """Every label's text under *obj*, in order."""
    out = []
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.get_child_count():
            out.extend(labels(c))
        else:
            get = getattr(c, "get_text", None)  # a label; a bare button has none
            if get is not None:
                out.append(get())
    return out


def find(obj, text):
    """The button under *obj* whose label says *text*."""
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.get_child_count() == 1 and text in labels(c):
            return c
        got = find(c, text) if c.get_child_count() else None
        if got is not None:
            return got
    return None


def hidden(obj):
    return obj.has_flag(lv.obj.FLAG.HIDDEN)


_headless.display(SW, SH)
_headless.pointer()


class Scope:
    def __init__(self):
        self.root = lv.obj(None)
        self.root.set_size(SW, SH)
        lv.screen_load(self.root)


scope = Scope()
ran = []
held = {"path": None}

# -- nothing registered: no button ----------------------------------------------

b = F.button(scope.root, scope, lambda: held["path"])
b.align(lv.ALIGN.BOTTOM_RIGHT, -8, -8)
held["path"] = "/sd/photos/IMG_0001.jpg"
F.refresh(b)
check(hidden(b), "with nothing registered the button is hidden")

# -- registered: the button shows, and lists what takes the file ----------------

F.register("Cast to", lambda p: p.endswith(".jpg"), lambda s, p: ran.append(("cast", p)))
check(not hidden(b), "it shows once an action is registered")
F.register("Send over Bluetooth", lambda p: True, lambda s, p: ran.append(("send", p)))
F.register("Cast to", lambda p: p.endswith(".jpg") or p.endswith(".mp3"), lambda s, p: ran.append(("cast", p)))
check(F.offered() == ["Cast to", "Send over Bluetooth"], "a label registered again is replaced, in its place: %r" % (F.offered(),))
check([a[0] for a in F.actions("/sd/notes.txt")] == ["Send over Bluetooth"], "only what takes a file is offered for it: %r" % (F.actions("/sd/notes.txt"),))

tap(b)
_headless.advance(50)
menu = scope.root.get_child(scope.root.get_child_count() - 1)
said = labels(menu)
check(said == ["IMG_0001.jpg", "Cast to", "Send over Bluetooth", "Cancel"], "the menu names the file and its actions: %r" % (said,))
tap(find(menu, "Cast to"))
_headless.advance(50)
check(ran == [("cast", "/sd/photos/IMG_0001.jpg")], "a choice runs its action on the file: %r" % (ran,))
check(scope.root.get_child_count() == 1, "and the menu goes: %d children" % scope.root.get_child_count())

# -- Cancel, and a file nothing takes ----------------------------------------------

F.unregister("Send over Bluetooth")
held["path"] = "/sd/notes.txt"
F.refresh(b)
tap(b)
_headless.advance(50)
menu = scope.root.get_child(scope.root.get_child_count() - 1)
check(labels(menu) == ["notes.txt", "Nothing here takes this kind of file.", "Cancel"], "a file nothing takes says so: %r" % (labels(menu),))
tap(find(menu, "Cancel"))
_headless.advance(50)
check(scope.root.get_child_count() == 1 and len(ran) == 1, "Cancel closes it and runs nothing")

# -- the last one goes: the button hides ------------------------------------------

F.unregister("Cast to")
check(hidden(b), "with nothing left registered the button hides again")
F.unregister("Cast to")  # twice is harmless
held["path"] = None
F.register("Cast to", lambda p: True, lambda s, p: None)
check(hidden(b), "with no file held it stays hidden")
b.delete()
F.unregister("Cast to")
check(not F._listeners and not F._buttons, "a deleted button stops listening: %r" % (F._listeners,))

print("%d checks, %d failed" % (COUNT[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
