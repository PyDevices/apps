# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw the Calculator screen without a window and save PNGs.

    python tests/calculator_shots.py OUT_DIR [WxH ...] [--light]

Needs LVGL (CPython's or MicroPython's) and Pillow for the PNG. Each size
gets a screen with ``1234.5 + 67`` typed, and a second with an error.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(_ROOT, "lib"), os.path.join(_ROOT, "tests"), _ROOT]

import _headless  # noqa: E402
import lvgl as lv  # noqa: E402


def keys(text):
    names = {"c": "C", "e": "CE", "n": "NEG", "s": "SQR", "q": "SQRT", "r": "INV", "%": "PCT"}
    return [names.get(c, c) for c in text]


def save_png(path, w, h):
    from PIL import Image

    raw = bytes(_headless._state["frame"])
    img = Image.frombuffer("RGB", (w, h), b"".join(
        bytes(((p >> 8) & 0xF8 | (p >> 13), (p >> 3) & 0xFC | ((p >> 9) & 3), (p << 3) & 0xF8 | ((p >> 2) & 7)))
        for p in (raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2))), "raw", "RGB", 0, 1)
    img.save(path)


def shoot(out, w, h, light):
    _headless.display(w, h)
    if light:
        from applibs.ui import look, theme

        look.refresh(dict(theme.LIGHT, ACCENT=theme.ACCENTS[1][1]))
    from apps.calculator import Screen

    scr = lv.obj(None)
    lv.screen_load(scr)
    scr.set_style_bg_color(__import__("applibs.ui.look", fromlist=["x"]).BG, 0)
    from apps.calculator import engine

    memory = os.path.join(out, "calculator-shots-memory.json")
    if os.path.exists(memory):
        os.remove(memory)
    screen = Screen(scr, w, h, modes=engine.tier(w, h) == "full", path=memory)
    for label, seq in (("typed", "1234.5+67"), ("error", "c1/0="), ("menu", "c5+3="), ("history", "c2*3%=c12*12=")):
        for k in keys(seq):
            screen.press(k)
        if label == "typed":
            screen.press("MS")
        if label == "menu":
            if not screen.modes:
                continue
            screen.press("mode standard")
        if label == "history":
            screen.press("history")
        for _ in range(5):
            _headless.advance(20)
        _headless.refresh()
        name = "%s/calculator-%dx%d-%s%s.png" % (out, w, h, label, "-light" if light else "")
        save_png(name, w, h)
        print(name)
        if label == "menu":
            screen.press("mode standard")
        if label == "history":
            screen.press("history")
    os.remove(memory)


if __name__ == "__main__":
    args = sys.argv[1:]
    light = "--light" in args
    args = [a for a in args if a != "--light"]
    out = args[0]
    os.makedirs(out, exist_ok=True)
    sizes = [tuple(int(n) for n in a.split("x")) for a in args[1:]] or [(320, 240)]
    # LVGL keeps one display per process: run each size in its own process.
    if len(sizes) > 1:
        import subprocess

        for w, h in sizes:
            subprocess.run([sys.executable, __file__, out, "%dx%d" % (w, h)] + (["--light"] if light else []), check=True, timeout=120)
    else:
        shoot(out, sizes[0][0], sizes[0][1], light)
