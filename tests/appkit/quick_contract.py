# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Quick settings (`applibs.ui.quick`) and the device's volume (`applibs.app.volume`)
on real LVGL with no window.

A board that can dim and plays through a routed ``audio_out``: the bar's
chevron and the compact cap drop the panel down, its sliders move the
backlight and every open output as they're dragged and save when the finger
lifts, an app's own volume plays as a share of the device's, and a tap
outside puts the panel away. A device with nothing to set keeps the cap's
tap for the picker.

    python tests/appkit/quick_contract.py
    micropython tests/appkit/quick_contract.py

``QUICK_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks must
then fail. Exits 1 if a check fails, 2 if something it needs isn't there.
"""

import json
import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
sys.path.insert(0, _HERE)
import _omnilib  # noqa: E402

_LIB = _omnilib.find(_ROOT)
_OMNI = _up(_LIB)
# lib first: tests/appkit would hide the real applibs.app.
_PATHS = [_join(_ROOT, "lib"), _TESTS, _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(2, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))
sys.path[:0] = _PATHS

try:
    import boarddev  # noqa: F401
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the quick settings checks:", e)
    sys.exit(2)

import _headless

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 480, 320


# -- the board: a PWM backlight, and an audio_out that opens outputs ----------


class _PWM:
    def __init__(self):
        self.duty = 0xFFFF

    def duty_u16(self, v):
        self.duty = v


class _Out:
    """An output with a volume, like audiodev's PCMOutput."""

    def __init__(self, is_open=True):
        self.volume = 100
        self.is_open = is_open
        self.played_at = []

    def set_volume(self, percent):
        self.volume = int(percent)
        self.played_at.append(self.volume)
        return self.volume


class _Module:
    pass


opened = []


def _audio_out(*args, is_open=True, **kwargs):
    # audiodev's outputs open on their first write, so most start closed.
    out = _Out(is_open)
    opened.append(out)
    return out


plain_board = _Module()   # no backlight to dim, no audio
board = _Module()
board.backlight = _PWM()
peripherals = _Module()
peripherals.audio_out = _audio_out
peripherals.FACTORY_ROLES = ("audio_out",)
peripherals.PERIPHERALS = ("audio_out",)
peripherals.AUDIO_OUT = None
sys.modules["board_config"] = plain_board
sys.modules["board_peripherals"] = peripherals

_headless.display(SW, SH)
_headless.pointer()

from applibs.app import backlight  # noqa: E402
from applibs.ui import bar as B  # noqa: E402
from applibs.app import data  # noqa: E402
from applibs.app import keys  # noqa: E402
from applibs.ui import quick as Q  # noqa: E402
from applibs.app import volume as V  # noqa: E402

B.clock._read_settings = lambda: {}
_root = _join(os.getenv("TMPDIR") or "/tmp", "quick_contract_%d" % (os.getpid() if hasattr(os, "getpid") else 0))
data.set_root(_root)


def _wipe():
    try:
        os.remove(_join(_root, "settings.json"))
    except OSError:
        pass


_wipe()

# -- plants: each must make a check fail -------------------------------------


def _plant_cap_ignores_quick():
    # The cap opens the picker even with quick settings to show.
    B.Bar._cap_tapped = lambda self: self._picker(None)


def _plant_volume_overrides_app():
    # The device's level replaces an app's own instead of scaling it.
    real = V.track

    def track(out):
        raw = out.set_volume
        real(out)
        out.set_volume = lambda p: raw(V.current())
        return out

    V.track = track
    V._Master.__call__ = lambda self, *a, **k: track(self.inner(*a, **k))


def _plant_lift_not_saved():
    # Lifting the finger saves nothing: the level is lost at the next start.
    real = Q.QuickSettings._slider

    def _slider(self, name, icon_name, lo, hi, now, put):
        return real(self, name, icon_name, lo, hi, now, lambda pct, save=True: put(pct, save=False))

    Q.QuickSettings._slider = _slider


def _plant_forgets_closed():
    # An output that isn't open at a drag is dropped, and never reached again.
    def _outputs():
        V._open[:] = [e for e in V._open if e[0].is_open]
        return V._open

    V._outputs = _outputs


def _plant_keeps_closed_apps():
    # An app's outputs stay after it closes, so app after app they pile up.
    V._forget = lambda entry: None


def _plant_stays_open():
    # A tap outside the panel leaves it up.
    Q.QuickSettings.close = lambda self: None


PLANTS = {
    "cap_ignores_quick": _plant_cap_ignores_quick,
    "volume_overrides_app": _plant_volume_overrides_app,
    "lift_not_saved": _plant_lift_not_saved,
    "stays_open": _plant_stays_open,
    "forgets_closed": _plant_forgets_closed,
    "keeps_closed_apps": _plant_keeps_closed_apps,
}
plant = os.getenv("QUICK_PLANT")
if plant:
    PLANTS[plant]()

keys.indev()


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def coords(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2 - a.x1 + 1, a.y2 - a.y1 + 1


def tap_at(x, y):
    _headless.touch(x, y, True, 50)
    _headless.touch(x, y, False, 50)
    settle(60)


def tap(obj):
    x, y, w, h = coords(obj)
    tap_at(x + w // 2, y + h // 2)


def drag(slider, value):
    """Move *slider* to *value* as a finger would: changed, then lifted."""
    slider.set_value(value, False)
    slider.send_event(lv.EVENT.VALUE_CHANGED, None)
    return lambda: slider.send_event(lv.EVENT.RELEASED, None)


def saved():
    try:
        with open(_join(_root, "settings.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# -- nothing to set: no quick settings, and the cap opens the picker ---------

check(Q.sliders() == [] and not Q.available(), "a device that can't dim, with no routed audio, has nothing to set")
asked = []
cap = B.Bar(compact=True, on_picker=lambda k: asked.append(("picker", k)), tick_ms=0,
            on_quick=lambda: asked.append(("quick",)), has_quick=Q.available)
tap(cap.root)
check(asked == [("picker", None)], "with nothing to set, the cap opens the picker: %r" % (asked,))
cap.close()

# -- a board that dims, and audio Connections routed --------------------------

sys.modules["board_config"] = board
check(Q.sliders() == ["brightness"], "a PWM backlight gives the brightness slider: %r" % (Q.sliders(),))
V.install(peripherals)
check(isinstance(peripherals.audio_out, V._Master) and V.can_set(), "installing wraps the board's audio_out")
V.install(peripherals)
check(peripherals.audio_out.inner is _audio_out, "and installing again doesn't wrap it twice")
check(Q.sliders() == ["brightness", "volume"] and Q.available(), "and the volume slider joins it: %r" % (Q.sliders(),))

first = peripherals.audio_out()
check(first.volume == 100, "with no level saved, an output plays at full: %r" % (first.volume,))

# -- the cap drops it down --------------------------------------------------

asked = []
cap = B.Bar(compact=True, on_picker=lambda k: asked.append(("picker", k)), tick_ms=0,
            on_quick=lambda: asked.append(("quick",)), has_quick=Q.available)
tap(cap.root)
check(asked == [("quick",)], "with something to set, the cap opens quick settings: %r" % (asked,))
cap.close()

# -- the full bar: the chevron at the right edge -----------------------------

asked = []
ready = [False]
full = B.Bar(compact=False, on_picker=lambda k: asked.append(("picker", k)), items=[], tick_ms=0,
             on_quick=lambda: asked.append(("quick",)), has_quick=lambda: ready[0])
check(full.quick is not None and full.quick.has_flag(lv.obj.FLAG.HIDDEN),
      "the full bar's chevron waits until there's something to set")
ready[0] = True
full.tick()
check(not full.quick.has_flag(lv.obj.FLAG.HIDDEN), "and shows at the next redraw once there is")
x, y, w, h = coords(full.quick)
check(x + w == SW - 4, "at the bar's right edge: %r" % ((x, w),))
tap(full.quick)
check(asked == [("quick",)], "tapping it opens quick settings: %r" % (asked,))
ready[0] = False
full.tick()
check(full.quick.has_flag(lv.obj.FLAG.HIDDEN), "and it hides again when there's nothing to set")
full.close()

# -- the panel --------------------------------------------------------------

told = []
qs = Q.QuickSettings(top=40, on_connections=lambda: told.append("connections"),
                     on_settings=lambda: told.append("settings"))
check(not qs.is_open(), "the panel is made hidden")
qs.open()
settle()
check(qs.is_open() and sorted(qs.rows) == ["brightness", "volume"], "open shows both sliders: %r" % (sorted(qs.rows),))
px, py, pw, ph = coords(qs.panel)
check(py == 40 and px + pw == SW and pw == Q.WIDTH, "it drops down from under the bar at the right: %r" % ((px, py, pw, ph),))
check(qs.rows["brightness"].get_value() == backlight.FULL and qs.rows["volume"].get_value() == V.FULL,
      "the sliders start where the levels are")

lift = drag(qs.rows["brightness"], 30)
check(abs(board.backlight.duty - int(0.30 * 0xFFFF)) <= 1, "dragging brightness dims the screen as it moves: %r" % (board.backlight.duty,))
check("brightness" not in saved(), "but saves nothing until the finger lifts")
lift()
check(saved().get("brightness") == 30, "lifting saves it: %r" % (saved(),))

lift = drag(qs.rows["volume"], 50)
check(first.volume == 50, "dragging volume moves an output already playing: %r" % (first.volume,))
lift()
check(saved().get("volume") == 50 and V.level() == 50, "lifting saves it: %r" % (saved(),))

first.set_volume(80)
check(first.volume == 40, "an app's own 80 %% plays at 40 %% on a device at 50 %%: %r" % (first.volume,))
second = peripherals.audio_out()
check(second.volume == 50, "an output opened now starts at the device's level: %r" % (second.volume,))
lift = drag(qs.rows["volume"], 100)
lift()
check(first.volume == 80 and second.volume == 100, "back at full, each plays at its own level: %r" % ((first.volume, second.volume),))
check("volume" not in saved(), "and full is the default, so nothing is kept for it: %r" % (saved(),))
first.is_open = False   # closed between songs
lift = drag(qs.rows["volume"], 20)
lift()
first.is_open = True
lift = drag(qs.rows["volume"], 60)
lift()
check(first.played_at[-1] == 48, "an output closed across a drag is still reached once it reopens: %r" % (first.played_at[-3:],))
third = peripherals.audio_out(is_open=False)
fourth = peripherals.audio_out(is_open=False)
check(third.volume == 60 and fourth.volume == 60, "outputs made but not yet written start at the device's level: %r" % ((third.volume, fourth.volume),))
lift = drag(qs.rows["volume"], 30)
lift()
check(third.volume == 30 and fourth.volume == 30, "and a drag reaches both before either opens: %r" % ((third.volume, fourth.volume),))
lift = drag(qs.rows["volume"], 20)
lift()

from appdev import App  # noqa: E402
from applibs.app.scope import AppScope  # noqa: E402

player = AppScope(App(), "player")
mine = peripherals.audio_out(is_open=False)
check(any(e[0] is mine for e in V._open), "an app's output is reached while the app runs")
player.close()
check(not any(e[0] is mine for e in V._open), "and forgotten when the app closes, so apps opened one after another don't pile up")
check(any(e[0] is first for e in V._open), "an output opened outside any app stays")

# A tap outside the panel puts it away.
tap_at(20, SH - 20)
check(not qs.is_open(), "a tap outside the panel closes it")
qs.open()
settle()
check(qs.rows["volume"].get_value() == 20, "opening again shows the level as it is now")
tap_at(px + 3, py + 3)   # its edge, clear of the sliders
check(qs.is_open(), "a tap on the panel itself leaves it up")
tap(qs.buttons["connections"])
check(told == ["connections"] and not qs.is_open(), "Connections closes the panel and opens the picker: %r" % (told,))
qs.open()
settle()
tap(qs.buttons["settings"])
check(told == ["connections", "settings"] and not qs.is_open(), "Settings does the same: %r" % (told,))

# -- the next start ----------------------------------------------------------

V.reset()
check(V.level() == 20 and V.current() == 20, "the saved level is the one at the next start: %r" % ((V.level(), V.current(), saved()),))

_wipe()
try:
    os.rmdir(_root)
except OSError:
    pass

if failures:
    print("%d of %d quick settings checks FAILED" % (len(failures), checks[0]))
    sys.exit(1)
print("ALL PASSED (%d quick settings checks)" % checks[0])
