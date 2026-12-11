# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The device's look (`applibs.ui.theme`) on real LVGL with no window.

Settings' Look card offers an accent and light or dark. A tap on a swatch
saves the accent, `applibs.ui.look`'s palette and the Shell's LVGL theme take
it, and Settings draws itself again in it on the same page. The light
switch does the same for the mode, and going back to the defaults leaves
nothing behind in ``settings.json``.

    python tests/appkit/theme_contract.py
    micropython tests/appkit/theme_contract.py

``THEME_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks must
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
_LIB = os.getenv("OMNIPYTHON_LIB") or _join(_ROOT, "..", "omnipython", "lib")
_OMNI = _up(_LIB)
# lib first: tests/appkit would hide the real applibs.app.
_PATHS = [_join(_ROOT, "lib"), _ROOT, _TESTS, _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))
sys.path[:0] = _PATHS

try:
    import boarddev  # noqa: F401
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the theme checks:", e)
    sys.exit(2)

import _headless

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


# Wide enough for Settings' list and page side by side.
SW, SH = 800, 480

_headless.display(SW, SH)
_headless.pointer()

from applibs.app import data  # noqa: E402
from applibs.app import keys  # noqa: E402
from applibs.app import shell  # noqa: E402
from applibs.ui import theme as T  # noqa: E402
from applibs.ui import look as ui  # noqa: E402

_root = _join(os.getenv("TMPDIR") or "/tmp", "theme_contract_%d" % (os.getpid() if hasattr(os, "getpid") else 0))
data.set_root(_root)


def _wipe():
    try:
        os.remove(_join(_root, "settings.json"))
    except OSError:
        pass


_wipe()

# -- plants: each must make a check fail -------------------------------------


def _plant_no_refresh():
    # The palette is read once, at import: a new look never reaches the apps.
    ui.refresh = lambda palette=None: None


def _plant_no_redraw():
    # Settings keeps the look it opened with.
    import apps.settings.device as dev

    dev._restyle = lambda scope: None


def _plant_any_accent():
    # A name that isn't an accent is taken, and saved.
    T.accent_rgb = lambda name=None: dict(T.ACCENTS).get(T.accent() if name is None else name, 0)


def _plant_defaults_saved():
    # Going back to the defaults writes them out rather than dropping them.
    real = T._save
    T._save = lambda key, value, default: real(key, value, None)


PLANTS = {
    "no_refresh": _plant_no_refresh,
    "no_redraw": _plant_no_redraw,
    "any_accent": _plant_any_accent,
    "defaults_saved": _plant_defaults_saved,
}
plant = os.getenv("THEME_PLANT")
if plant and plant != "no_redraw":
    PLANTS[plant]()

shell.apply_theme()
keys.indev()


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def coords(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2 - a.x1 + 1, a.y2 - a.y1 + 1


def tap(obj):
    x, y, w, h = coords(obj)
    _headless.touch(x + w // 2, y + h // 2, True, 50)
    _headless.touch(x + w // 2, y + h // 2, False, 50)
    settle(100)


def walk(obj, cls, out=None):
    out = [] if out is None else out
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.check_type(cls):
            out.append(c)
        walk(c, cls, out)
    return out


def saved():
    try:
        with open(_join(_root, "settings.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def rgb(color):
    return (color.red << 16) | (color.green << 8) | color.blue


# -- the defaults ---------------------------------------------------------------

check(T.accent() == "Teal" and not T.light(), "a new device is teal and dark: %r %r" % (T.accent(), T.light()))
check(rgb(ui.ACCENT) == 0x009688 and rgb(ui.BG) == ui.DARK["BG"] and rgb(ui.TEXT) == 0xFFFFFF,
      "applibs.ui.look starts on the dark palette in teal")
check(rgb(ui.WHITE) == rgb(ui.TEXT), "WHITE, what apps draw text in, is the palette's text colour")
check(rgb(lv.screen_active().get_style_bg_color(0)) == ui.DARK["BG"], "the Shell puts the dark screen colour behind the apps")
check(ui.DARK is T.DARK and ui.LIGHT is T.LIGHT and T.screen() == T.DARK["BG"], "applibs.ui.look draws from applibs.ui.theme's palettes, and the screen is the dark one's BG")
refused = None
try:
    T.set_accent("Mauve")
except ValueError as e:
    refused = e
check(refused is not None and T.accent() == "Teal" and "accent" not in saved(),
      "an accent that isn't one of ACCENTS is refused and nothing is saved")

# -- Settings, open on the Device page ------------------------------------------

import apps.settings as settings  # noqa: E402
from apps.settings import pages  # noqa: E402

if plant == "no_redraw":
    PLANTS[plant]()


class _Scope:
    size = (SW, SH)
    root = lv.screen_active()
    at = "Device"

    def __init__(self):
        self.closing = []

    def after(self, ms, callback):
        t = lv.timer_create(lambda t: callback(t), ms, None)
        t.set_repeat_count(1)
        return t

    def on_close(self, fn):
        self.closing.append(fn)

    def store(self, name=None):
        return {}


scope = _Scope()
settings.main(scope)
settle()
check(settings.view is not None and settings.view.page == "Device", "Settings opens on the Device page")


def look_card():
    for lab in walk(settings.view.body, lv.label_class):
        if lab.get_text() == "Look":
            return lab.get_parent()
    return None


card = look_card()
check(card is not None, "the Device page has a Look card")
swatches = walk(card, lv.button_class) if card else []
check(len(swatches) == len(T.ACCENTS), "a swatch for each accent: %d" % (len(swatches),))
check(swatches and swatches[0].get_style_border_width(0) > 0 and all(s.get_style_border_width(0) == 0 for s in swatches[1:]),
      "the accent in use, teal, wears the ring")
row = settings.view.rows["Device"]
check(rgb(row.get_style_bg_color(0)) == 0x009688, "the page on show is marked in the accent")

# -- a new accent ---------------------------------------------------------------------

blue = [i for i, (n, _) in enumerate(T.ACCENTS) if n == "Blue"][0]
tap(swatches[blue])
check(saved().get("accent") == "Blue", "tapping Blue saves it: %r" % (saved(),))
check(rgb(ui.ACCENT) == 0x2196F3, "applibs.ui.look's accent is blue now: %06x" % (rgb(ui.ACCENT),))
check(settings.view.page == "Device", "Settings is still on the Device page")
row = settings.view.rows["Device"]
check(rgb(row.get_style_bg_color(0)) == 0x2196F3, "and draws itself again in blue: %06x" % (rgb(row.get_style_bg_color(0)),))
card = look_card()
swatches = walk(card, lv.button_class) if card else []
check(len(swatches) > blue and swatches[blue].get_style_border_width(0) > 0, "and Blue wears the ring now")
check(lv.theme_get_color_primary(lv.screen_active()).blue > 0xC0, "the Shell's LVGL theme takes the accent")

# -- light mode -------------------------------------------------------------------------

sw = walk(card, lv.switch_class)[0] if card else None
check(sw is not None and not sw.has_state(lv.STATE.CHECKED), "the light switch is off on a dark device")
if sw is not None:
    tap(sw)
check(saved().get("light") is True and T.light(), "the switch saves light mode: %r" % (saved(),))
check(rgb(ui.BG) == ui.LIGHT["BG"] and rgb(ui.TEXT) == ui.LIGHT["TEXT"] and rgb(ui.CARD) == ui.LIGHT["CARD"],
      "applibs.ui.look's palette is the light one")
check(rgb(scope.root.get_style_bg_color(0)) == ui.LIGHT["BG"], "Settings' screen is light")
card = look_card()
title = None
for lab in walk(card, lv.label_class) if card else []:
    if lab.get_text() == "Look":
        title = lab
check(card is not None and rgb(card.get_style_bg_color(0)) == ui.LIGHT["CARD"], "its cards are light")
check(title is not None and rgb(title.get_style_text_color(0)) == ui.LIGHT["TEXT"], "and their text is dark")
row = settings.view.rows["Device"]
check(rgb(row.get_child(0).get_style_image_recolor(0)) == rgb(row.get_child(1).get_style_text_color(0)) == 0xFFFFFF,
      "the marked page's icon and title both read white on the accent")
sw = walk(card, lv.switch_class)[0] if card else None
check(sw is not None and sw.has_state(lv.STATE.CHECKED), "the switch shows light mode on")

# -- back to the defaults ----------------------------------------------------------------

if sw is not None:
    tap(sw)
card = look_card()
swatches = walk(card, lv.button_class) if card else []
if swatches:
    tap(swatches[0])
check(saved() == {}, "teal and dark again leave nothing saved: %r" % (saved(),))
check(rgb(ui.ACCENT) == 0x009688 and rgb(ui.BG) == ui.DARK["BG"], "and applibs.ui.look is back on the dark palette")

for fn in scope.closing:
    fn()
check(pages.on_look is None, "closing Settings lets the look go")

# Settings' pages leave their own files in the data root: take the lot away.
for name in os.listdir(_root):
    os.remove(_join(_root, name))
os.rmdir(_root)
print("%d checks" % checks[0])
if failures:
    print("%d FAILED" % len(failures))
    sys.exit(1)
print("ALL PASSED")
