# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Run Stompbox on a computer and script it, to prove it from a recording.

    micropython -X heapsize=128M tools/stompbox/drive.py [--effect NAME]
        [--tone] [--record OUT.wav] [--turn T:knob=value ...]
        [--bypass T ...] [--midi T:HEX ...] [--master T:LEVEL ...] [--meter]
        [--shot T:OUT.raw ...] [--live ID] [--out ID] [--quit-after SECONDS]
        [--size WxH]

--effect puts that effect in the signal path, in place of the one the app
opens with. --tone plays a looped 110 Hz saw in place of a live input, which
a computer without a capture device doesn't have. --turn moves knob "knob"
(its label, as the screen shows it), T seconds after start, through the same
path a hand takes; --bypass presses the footswitch, and --midi sends the MIDI
bytes in HEX (such as C000, program change 0) to the switch. --master moves
the master, 0 to 1. --record writes what goes to the output. --meter prints
the level meter each time it changes. --shot saves the screen T seconds after
start, as a line "W H" and then the pixels in RGB565.
"""

import array
import os
import struct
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


opts = {"effect": None, "tone": False, "record": None, "turns": [], "quit": None,
        "meter": False, "shots": []}
size = "800x480"
argv = sys.argv[1:]
while argv:
    a = argv.pop(0)
    if a == "--effect":
        opts["effect"] = argv.pop(0)
    elif a == "--tone":
        opts["tone"] = True
    elif a == "--record":
        opts["record"] = argv.pop(0)
    elif a == "--turn":
        t, kv = argv.pop(0).split(":", 1)
        k, v = kv.split("=", 1)
        opts["turns"].append((float(t), "turn", (k, float(v))))
    elif a == "--bypass":
        opts["turns"].append((float(argv.pop(0)), "bypass", None))
    elif a == "--midi":
        t, hexed = argv.pop(0).split(":", 1)
        opts["turns"].append((float(t), "midi", bytes.fromhex(hexed)))
    elif a == "--master":
        t, v = argv.pop(0).split(":", 1)
        opts["turns"].append((float(t), "master", float(v)))
    elif a == "--meter":
        opts["meter"] = True
    elif a == "--shot":
        t, path = argv.pop(0).split(":", 1)
        opts["shots"].append((float(t), path))
    elif a == "--live":
        setenv("STOMPBOX_INPUT", argv.pop(0))
    elif a == "--out":
        setenv("STOMPBOX_OUT", argv.pop(0))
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
taken = []


class Tone:
    """A looped 110 Hz saw at about -9 dBFS, standing in for a live input."""

    kind = "live"
    clocks = 1
    clock = "device"
    name_in = "a test tone"
    sample_rate = 48000
    channel_count = 2
    seconds = 0

    def __init__(self):
        period = self.sample_rate // 110
        data = array.array("h", bytes(period * 4 * 8))
        for i in range(period * 8):
            v = (i % period) * 24000 // period - 12000
            data[2 * i] = data[2 * i + 1] = v
        self._data = data

    def source(self):
        import audiocore

        return audiocore.RawSample(self._data, channel_count=2, sample_rate=self.sample_rate)

    def name(self):
        return "a test tone"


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


def write_wav(path, pcm):
    data = pcm.tobytes() if hasattr(pcm, "tobytes") else bytes(pcm)
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt ")
        f.write(struct.pack("<IHHIIHH", 16, 1, 2, 48000, 48000 * 4, 4, 16))
        f.write(b"data" + struct.pack("<I", len(data)) + data)


def begin(a):
    if opts["effect"]:
        a.pick(opts["effect"])
    if opts["tone"]:
        a.use_input(Tone())
    if opts["record"]:
        a.engine.listener = lambda samples, lost: taken.append(bytes(samples))


def poll(_):
    mod = sys.modules.get("apps.stompbox.app")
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
        elif what == "bypass":
            a.toggle_bypass()
            print("%.2f s: %s" % (elapsed, "bypassed" if a.rig.bypassed else "on"))
        elif what == "midi":
            a.switches.feed(arg, ticks_ms())
            print("%.2f s: MIDI %s, %s" % (elapsed, arg.hex(), "bypassed" if a.rig.bypassed else "on"))
        else:
            key, value = arg
            a.screen.knobs[key].turn(value)
            print("%.2f s: %s = %.1f" % (elapsed, key, value))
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
        if opts["record"]:
            a.engine.listener = None
            write_wav(opts["record"], b"".join(taken))
            print("recorded %d bytes to %s" % (sum(len(t) for t in taken), opts["record"]))
        window.request_quit()


keep = lv.timer_create(poll, 20, None)
applibs.app.run("stompbox")
