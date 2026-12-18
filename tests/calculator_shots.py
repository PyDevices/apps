# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw the Calculator screen without a window and save PNGs.

    python tests/calculator_shots.py OUT_DIR [WxH ...] [--light]

Needs LVGL (CPython's or MicroPython's) and Pillow for the PNG. Each size
gets a shot of every mode that screen has: Standard typed, in an error and
with its history and menu open, then Scientific, Programmer and the
converters.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(_ROOT, "lib"), os.path.join(_ROOT, "tests"), _ROOT]

import _headless  # noqa: E402
import lvgl as lv  # noqa: E402


def keys(text):
    """One key a character; a word in braces is a key by name."""
    names = {"c": "C", "e": "CE", "n": "NEG", "s": "SQR", "q": "SQRT", "r": "INV", "%": "PCT"}
    out = []
    i = 0
    while i < len(text):
        if text[i] == "{":
            j = text.index("}", i)
            out.append(text[i + 1:j])
            i = j + 1
        else:
            out.append(names.get(text[i], text[i]))
            i += 1
    return out


# (label, mode, keys, what to do with the screen after the keys)
SHOTS = (
    ("standard-typed", "standard", "1234.5+67{MS}", None),
    ("standard-error", "standard", "c1/0=", None),
    ("standard-history", "standard", "c2*3%=c12*12=", "history"),
    ("standard-menu", "standard", "c5+3=", "menu"),
    ("scientific", "scientific", "2*{PI}{DEG}{2ND}", None),
    ("scientific-sin", "scientific", "30{SIN}", None),
    ("scientific-expr", "scientific", "(2+3){POW}2{SQRT}", None),
    ("scientific-hyp", "scientific", "5{HYP}{2ND}{FE}", None),
    ("scientific-history", "scientific", "2+3=2*{PI}=9{SQRT}=", "history"),
    ("programmer", "programmer", "{HEX}ff{AND}f0=", None),
    ("programmer-byte", "programmer", "{BYTE}{DEC}127+1=", None),
    ("programmer-bin", "programmer", "{BIN}1011{LSH}10=", None),
    ("length", "length", "12.5", None),
    ("temperature", "temperature", "100", None),
    ("data", "data", "1500", None),
    ("data-units", "data", "1500", "units"),
)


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
    full = engine.tier(w, h) == "full"
    screen = Screen(scr, w, h, modes=full, path=memory)
    for label, mode, seq, after in SHOTS:
        if mode != "standard" and not full:
            continue
        if after == "menu" and not full:
            continue
        if mode != screen.mode:
            screen.press("mode " + mode)
        screen.press("C")
        while mode == "scientific" and screen.calc.label("DEG") != "DEG":
            screen.press("DEG")
        for toggle in ("2ND", "HYP", "FE"):
            if screen.calc.toggled(toggle):
                screen.press(toggle)
        for k in keys(seq):
            screen.press(k)
        if after == "history":
            screen.press("history")
        elif after == "menu":
            screen.press("mode standard")
        elif after == "units":
            screen.fields[0][0].open()
        for _ in range(5):
            _headless.advance(20)
        _headless.refresh()
        name = "%s/calculator-%dx%d-%s%s.png" % (out, w, h, label, "-light" if light else "")
        save_png(name, w, h)
        print(name)
        if after == "history":
            screen.press("history")
        elif after == "menu":
            screen.press("mode standard")
        elif after == "units":
            screen.fields[0][0].close()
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
