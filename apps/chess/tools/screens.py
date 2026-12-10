# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Save the board in every theme as PNGs, drawn with no window.

    python tools/screens.py OUT_DIR [WIDTH HEIGHT]

Each picture is a game a few moves in, with a piece picked up (its moves
dotted), the last move marked and a king in check glowing: one per theme,
``OUT_DIR/chess-<theme>-<W>x<H>.png``. Needs LVGL, svgio and Pillow for
CPython, and applibs from this repository's ``lib/``.
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(APP)), "lib"))
sys.path.insert(0, os.path.dirname(APP))
sys.path.insert(0, os.path.join(APP, "tests"))

import _headless  # noqa: E402
from PIL import Image  # noqa: E402

# An Italian game where White's bishop takes on f7 with check.
MOVES = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "d2d3", "f8c5", "c4f7"]


def main(out, width, height):
    from chess import app as chess_app
    from chess import art, engine

    os.makedirs(out, exist_ok=True)
    _headless.display(width, height)
    lv = _headless.lv
    from applibs.ui import look as ui

    ui.apply_theme()
    for index, theme in enumerate(art.THEMES):
        screen = lv.obj(None)
        screen.set_style_bg_color(ui.BG, 0)
        lv.screen_load(screen)
        scope = _headless.Scope(width, height)
        store = {"theme": index, "moves": MOVES, "side": engine.BLACK}
        scope.store = lambda name=None, store=store: store
        a = chess_app.App(scope)
        a.tap(engine.square_of("e8"))  # Black's king, in check: its ways out show
        time.sleep(0.4)
        a._tick()
        raw = os.path.join(out, "frame.raw")
        _headless.save_raw(raw)
        with open(raw, "rb") as f:
            w, h = (int(v) for v in f.readline().split())
            data = f.read()
        os.remove(raw)
        img = Image.frombytes("RGB", (w, h), data, "raw", "BGR;16")
        path = os.path.join(out, "chess-%s-%dx%d.png" % (theme.name.lower(), w, h))
        img.save(path)
        print(path)
        scope.close()


if __name__ == "__main__":
    size = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (800, 480)
    main(sys.argv[1], *size)
