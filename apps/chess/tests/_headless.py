# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A display with no window, and a scope whose timers the script fires.

Runs on CPython and on unix MicroPython, so the checks and the screenshot
script draw the real board without SDL. The worker runs each job at once.
"""

import lvgl as lv

_state = {}
_stores = {}


def display(width, height):
    """Make a *width* x *height* RGB565 display; return its frame buffer."""
    if not lv.is_initialized():
        lv.init()
    frame = bytearray(width * height * 2)
    disp = lv.display_create(width, height)
    disp.set_color_format(lv.COLOR_FORMAT.RGB565)

    def flush(d, area, pixels):
        d.flush_ready()

    disp.set_flush_cb(flush)
    disp.set_buffers(frame, None, len(frame), lv.DISPLAY_RENDER_MODE.DIRECT)
    disp.set_default()
    _state["display"] = disp
    _state["frame"] = frame
    _state["size"] = (width, height)
    return frame


def advance(ms):
    """Move LVGL's clock on by *ms* and run its timers."""
    lv.tick_inc(ms)
    lv.timer_handler()


def save_raw(path):
    """Draw what is due and write the frame: a ``width height`` line, then RGB565."""
    lv.refr_now(_state["display"])
    width, height = _state["size"]
    with open(path, "wb") as f:
        f.write(b"%d %d\n" % (width, height))
        f.write(_state["frame"])


class Timer:
    def __init__(self, scope, ms, callback, periodic):
        self.ms = ms
        self.callback = callback
        self.periodic = periodic
        self.running = True
        self.due = scope.now + ms

    def deinit(self):
        self.running = False


class Worker:
    """applibs.app's worker, run at once on the calling thread."""

    def submit(self, work, done=None, key=None, release=None):
        try:
            value, error = work(), None
        except Exception as e:  # noqa: BLE001 - handed to done(), as applibs.app does
            value, error = None, e
        if done is not None:
            done(value, error)


class Scope:
    """What the app needs of an applibs.app scope."""

    def __init__(self, width, height, data_dir=None):
        self.root = lv.screen_active()
        self.size = (width, height)
        self.rect = (0, 0, width, height)
        self.data_dir = data_dir
        self.now = 0
        self.timers = []
        self.closes = []
        self.closed = False
        self.worker = Worker()

    def store(self, name=None):
        """One dict per name, kept while the script runs, as applibs.app keeps it."""
        return _stores.setdefault(name, {})

    def every(self, ms, callback=None):
        t = Timer(self, ms, callback, True)
        self.timers.append(t)
        return t

    def after(self, ms, callback=None):
        t = Timer(self, ms, callback, False)
        self.timers.append(t)
        return t

    def on_close(self, fn):
        self.closes.append(fn)

    def run(self, rounds=1):
        """Move the clock on 10 ms *rounds* times, firing what falls due."""
        for _ in range(rounds):
            self.now += 10
            for t in list(self.timers):
                if not t.running or self.now < t.due:
                    continue
                if t.periodic:
                    t.due = self.now + t.ms
                else:
                    t.running = False
                t.callback(t)
            self.timers = [t for t in self.timers if t.running]
            advance(10)

    def close(self):
        for fn in self.closes:
            fn()


_pointer = {"x": 0, "y": 0, "pressed": False}


def pointer():
    """Make (once) a pointer input; move it with ``touch()``."""
    if "pointer" not in _state:

        def read(indev, data):
            data.point.x = _pointer["x"]
            data.point.y = _pointer["y"]
            data.state = lv.INDEV_STATE.PRESSED if _pointer["pressed"] else lv.INDEV_STATE.RELEASED

        indev = lv.indev_create()
        indev.set_type(lv.INDEV_TYPE.POINTER)
        indev.set_read_cb(read)
        _state["pointer"] = indev
    return _state["pointer"]


def touch(x, y, pressed, ms=40):
    """Put the pointer at (*x*, *y*), pressed or not, and let *ms* pass."""
    _pointer["x"] = x
    _pointer["y"] = y
    _pointer["pressed"] = pressed
    for _ in range(ms // 10):
        advance(10)


def tap(x, y):
    touch(x, y, True)
    touch(x, y, False)


def centre(obj):
    """The middle of an LVGL object, in screen coordinates."""
    obj.update_layout()  # something just built has no place until then
    area = lv.area_t()
    obj.get_coords(area)
    return (area.x1 + area.x2) // 2, (area.y1 + area.y2) // 2
