# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Run MultiFX on a computer and script it, to prove it from a recording.

    micropython -X heapsize=128M tools/multifx/drive.py [--tone]
        [--chain NAME,NAME,...] [--board NAME]
        [--record OUT.wav] [--turn T:SLOT:knob=value ...] [--switch T:SLOT ...]
        [--select T:SLOT ...] [--master T:LEVEL ...] [--meter]
        [--shot T:OUT.raw ...] [--live ID] [--out ID] [--quit-after SECONDS]
        [--size WxH]

--tone feeds the app a generated guitar-like tone in place of its input,
whether or not the computer has one to open. --chain puts those pedals on the board in that order, in place of the one the
app opens with; --board loads a starter or saved board by name. --turn moves
knob "knob" (its label, as the screen shows it) on the pedal in slot SLOT,
counted from 0, T seconds after start, through the same path a hand takes;
--switch presses that slot's footswitch, and --select taps the pedal.
--master moves the master, 0 to 1. --record writes what goes to the output.
--meter prints the level meter each time it changes. --shot saves the screen T
seconds after start, as a line "W H" and then the pixels in RGB565.
"""

import os
import sys

here = __file__.replace("\\", "/")
ROOT = here[: here.rfind("/tools/")] if "/tools/" in here else "."
sys.path.insert(0, ROOT + "/lib")
sys.path.insert(0, ROOT)
os.chdir(ROOT)


def setenv(name, value):
    """For this process and what it imports: CPython's os.getenv reads
    os.environ, which os.putenv leaves alone."""
    os.putenv(name, value)
    if hasattr(os, "environ"):
        os.environ[name] = value


opts = {"tone": False, "chain": None, "board": None, "record": None, "turns": [],
        "quit": None, "meter": False, "shots": []}
size = "800x480"
argv = sys.argv[1:]
while argv:
    a = argv.pop(0)
    if a == "--tone":
        opts["tone"] = True
    elif a == "--chain":
        opts["chain"] = argv.pop(0).split(",")
    elif a == "--board":
        opts["board"] = argv.pop(0)
    elif a == "--record":
        opts["record"] = argv.pop(0)
    elif a == "--turn":
        t, slot, kv = argv.pop(0).split(":", 2)
        k, v = kv.split("=", 1)
        opts["turns"].append((float(t), "turn", (int(slot), k, float(v))))
    elif a == "--switch":
        t, slot = argv.pop(0).split(":", 1)
        opts["turns"].append((float(t), "switch", int(slot)))
    elif a == "--select":
        t, slot = argv.pop(0).split(":", 1)
        opts["turns"].append((float(t), "select", int(slot)))
    elif a == "--master":
        t, v = argv.pop(0).split(":", 1)
        opts["turns"].append((float(t), "master", float(v)))
    elif a == "--meter":
        opts["meter"] = True
    elif a == "--shot":
        t, path = argv.pop(0).split(":", 1)
        opts["shots"].append((float(t), path))
    elif a == "--live":
        setenv("MULTIFX_INPUT", argv.pop(0))
    elif a == "--out":
        setenv("MULTIFX_OUT", argv.pop(0))
    elif a == "--quit-after":
        opts["quit"] = float(argv.pop(0))
    elif a == "--size":
        size = argv.pop(0)
    else:
        raise SystemExit("unknown option " + a)
opts["turns"].sort(key=lambda turn: turn[0])
opts["shots"].sort()
w, h = size.lower().split("x")
setenv("OMNIPYTHON_WIDTH", w)
setenv("OMNIPYTHON_HEIGHT", h)
setenv("OMNIPYTHON_SCALE", "1")

import applibs.app  # noqa: E402
import lvgl as lv  # noqa: E402
from appdev import lvgl
window = lvgl.start()
from multimer import ticks_diff, ticks_ms  # noqa: E402

t0 = [None]
begun = [False]
shown = [None]


def shot(path):
    """The screen as LVGL draws it, so it needs no window."""
    snap = lv.snapshot_take(lv.screen_active(), lv.COLOR_FORMAT.RGB565)
    w, h, stride = snap.header.w, snap.header.h, snap.header.stride
    pixels = bytes(snap.data.__dereference__(snap.data_size))
    with open(path, "wb") as f:
        f.write(("%d %d\n" % (w, h)).encode())
        for y in range(h):
            f.write(pixels[y * stride:y * stride + w * 2])
    # Some LVGL builds (the Windows port's) don't bind draw_buf_destroy; there
    # the buffer goes with the garbage.
    free = getattr(lv, "draw_buf_destroy", None)
    if free is not None:
        free(snap)


class ToneInput:
    """A looped, picked-string-like tone, played the way a live input is: an
    input the engine takes a source from. It is no file player."""

    kind = "test"
    clock = "device"
    clocks = 1
    drift = None
    name_in = "test tone"
    sample_rate = 48000
    channel_count = 2

    def __init__(self):
        import array
        import math

        n = 48000
        pcm = array.array("h", bytes(4 * n))
        for i in range(n):
            t = i / 48000
            # A 110 Hz note and its overtones, one second, so the loop is exact.
            v = sum(math.sin(2 * math.pi * 110 * k * t) / k for k in (1, 2, 3, 4, 5))
            pcm[2 * i] = pcm[2 * i + 1] = int(v * 2000 * (1 - 0.5 * t))
        self._pcm = pcm

    def source(self):
        import audiocore

        return audiocore.RawSample(self._pcm, channel_count=2, sample_rate=48000)

    def name(self):
        return "test tone"


def begin(a):
    if opts["chain"]:
        while a.engine.pedals:
            a.select(0)
            a.remove_selected()
        for name in opts["chain"]:
            a.select(len(a.engine.pedals))
            a.add_pedal(name)
        a.select(0)
    if opts["board"]:
        names = [b["name"] for b in a._boards]
        a.load_board(names.index(opts["board"]))
    if opts["tone"]:
        a.engine.set_input(ToneInput())  # closes a live input it replaces
        a.screen.show_live("test tone  %s  %s" % (lv.SYMBOL.RIGHT, a.output.describe()), "generated, looped")
        a.engine.play()
    if opts["record"]:
        a.engine.record(opts["record"])


def poll(_):
    mod = sys.modules.get("apps.multifx.app")
    a = mod.current if mod is not None else None
    if a is None:
        return
    if not begun[0]:
        begun[0] = True
        t0[0] = ticks_ms()
        begin(a)
    elapsed = ticks_diff(ticks_ms(), t0[0]) / 1000
    while opts["turns"] and opts["turns"][0][0] <= elapsed:
        _, what, arg = opts["turns"].pop(0)
        if what == "master":
            a.set_master(arg)
            print("%.2f s: master = %.3f" % (elapsed, arg))
        elif what == "switch":
            a.toggle(arg)
            print("%.2f s: slot %d switched %s" % (elapsed, arg, "on" if a.engine.pedals[arg].on else "off"))
        elif what == "select":
            a.select(arg)
            print("%.2f s: slot %d selected" % (elapsed, arg))
        else:
            slot, key, value = arg
            a.select(slot)
            a.screen.knobs[key].turn(value)
            print("%.2f s: slot %d %s = %.1f" % (elapsed, slot, key, value))
    if opts["meter"] and shown[0] != (a.level_steps, a.clip):
        shown[0] = (a.level_steps, a.clip)
        print("%.2f s: level %d of %d%s" % (
            elapsed, a.level_steps, a.screen.level_bar.get_max_value(), "  CLIP" if a.clip else ""))
    while opts["shots"] and opts["shots"][0][0] <= elapsed:
        _, path = opts["shots"].pop(0)
        shot(path)
        print("%.2f s: screen saved to %s" % (elapsed, path))
    if opts["quit"] is not None and elapsed >= opts["quit"]:
        opts["quit"] = None
        n = a.engine.stop_recording()
        if n is not None:
            print("recorded %d frames to %s" % (n, opts["record"]))
        window.request_quit()


keep = lv.timer_create(poll, 20, None)
applibs.app.run("multifx")
