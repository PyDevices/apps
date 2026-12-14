# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Save the receiver's screen in each of its states, from the demo, as PNGs.

    python apps/btreceiver/tools/shots.py [OUT_DIR] [STATE ...] [--size WxH] [--round] [--small-lvgl]

Run it from the repository's root with CPython, lvgl, svgio, jpegio and
Pillow. The states are the demo's: pairing, idle, playing, paused,
nocover, long, incoming and call. Each one opens the app under the status bar, the way a board shows
it, waits for the demo to settle and saves ``OUT_DIR/<state>.png``. No
window opens. ``--round`` shows it as a round panel does (a square size).
``--small-lvgl`` draws with the fonts and optional modules of a small board.
With no OUT_DIR the pictures replace the README's, in the
app's ``docs/images``.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

STATES = ("pairing", "idle", "playing", "paused", "nocover", "long", "untitled", "incoming", "call")
CALL_STATES = ("incoming", "call")  # shown with the calls setting on
WAIT_MS = 1500
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")


def one(out, state, size, round_=False, small_lvgl=False):
    """Open the app in *state* in this process and save the screen."""
    root = os.getcwd()
    sys.path.insert(0, os.path.join(root, "lib"))
    sys.path.insert(0, root)
    if small_lvgl:
        sys.path.append(os.path.join(root, "tests"))
        import _small_lvgl

        _small_lvgl.install()
    w, h = size.split("x")
    # The calls setting from a data folder of its own: on for the call
    # states, off (the default) for the rest.
    data = tempfile.mkdtemp()
    os.makedirs(os.path.join(data, "btreceiver"))
    with open(os.path.join(data, "btreceiver", "config.json"), "w") as f:
        json.dump({"calls": state in CALL_STATES}, f)
    os.environ.update({"OMNIPYTHON_WIDTH": w, "OMNIPYTHON_HEIGHT": h, "OMNIPYTHON_SCALE": "1",
                       "SDL_VIDEODRIVER": "dummy", "BTRECEIVER_DEMO": state, "APPKIT_DATA": data})
    import lvgl as lv
    from PIL import Image

    import applibs.app
    from applibs.app.launcher import Launcher
    from applibs.app.shell import Shell
    from appdev import lvgl
    app = lvgl.start()
    if round_:
        import board_config

        board_config.display_drv.round = True
    from multimer import ticks_diff, ticks_ms

    # As applibs.app.run builds it: the status bar over the app.
    launcher = Launcher(app)
    launcher.scan("apps")
    launcher.home = "home"
    launcher.shell = Shell(launcher, bar=True)
    launcher.boot("btreceiver")
    t0 = ticks_ms()

    def grab(obj):
        snap = lv.snapshot_take(obj, lv.COLOR_FORMAT.ARGB8888)
        sw, sh, stride = snap.header.w, snap.header.h, snap.header.stride
        px = bytes(snap.data.__dereference__(snap.data_size))
        snap.destroy() if hasattr(snap, "destroy") else None
        rows = b"".join(px[y * stride : y * stride + sw * 4] for y in range(sh))
        return Image.frombytes("RGBA", (sw, sh), rows, "raw", "BGRA")

    def poll(_):
        try:
            _poll()
        except BaseException:
            import traceback

            traceback.print_exc()
            os._exit(1)

    def _poll():
        if ticks_diff(ticks_ms(), t0) < WAIT_MS:
            return
        img = grab(lv.screen_active()).convert("RGB")
        # The status bar is on the top layer, over every app.
        top = grab(lv.layer_top())
        img.paste(top, (0, 0), top)
        # The Home button is on the system layer, over every app.
        b = launcher.shell.home_button
        if b is not None and not b.has_flag(lv.obj.FLAG.HIDDEN):
            area = lv.area_t()
            b.get_coords(area)
            img.paste(grab(b), (area.x1, area.y1), grab(b))
        if round_:
            # What a round panel shows: the circle, black outside it.
            from PIL import ImageDraw

            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).ellipse((0, 0, img.size[0] - 1, img.size[1] - 1), fill=255)
            img = Image.composite(img, Image.new("RGB", img.size, 0), mask)
        path = os.path.join(out, state + ".png")
        img.save(path)
        print("saved", path, flush=True)
        shutil.rmtree(data, ignore_errors=True)
        os._exit(0)

    timer = lv.timer_create(poll, 50, None)  # kept: a dropped timer is deleted
    applibs.app.serve()
    return timer


def main():
    args = sys.argv[1:]
    size = "800x480"
    flags = [flag for flag in ("--round", "--small-lvgl") if flag in args]
    for flag in flags:
        args.remove(flag)
    if "--size" in args:
        i = args.index("--size")
        size = args[i + 1]
        del args[i : i + 2]
    if "--one" in args:
        args.remove("--one")
        one(args[0], args[1], size, "--round" in flags, "--small-lvgl" in flags)
        return
    out = DOCS
    if args and args[0] not in STATES:
        out = args.pop(0)
    os.makedirs(out, exist_ok=True)
    for state in args or STATES:
        # One process per state: the display opens once per process.
        cmd = [sys.executable, __file__, "--one", out, state, "--size", size] + flags
        subprocess.run(cmd, timeout=120, check=True)


if __name__ == "__main__":
    main()
