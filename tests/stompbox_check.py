# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Stompbox's one effect, its bypass, its MIDI switch and what it keeps, on the
real engine and the real pump.

    python tests/stompbox_check.py [--plant NAME]

Runs on CPython and unix MicroPython with audiodsp, audioeffects, audiodev
and this repository's root on the path. The rig gets a stand-in output that
keeps the graph it was given, and an input made here: a loud tone. The script
pulls the graph through the pump, as a speaker would, and reads what played
off the pump's tap. The effects are real audioeffects effects.

``--plant`` breaks Stompbox one way, and the run must then fail: see `PLANTS`.
Prints ``all passed``, or ``FAIL`` lines and exit status 1.
"""

import json
import math
import os
import sys
from array import array

import audiocore
from audiodev import pump

from apps.stompbox import BLOCK_FRAMES, CHANNELS, SAMPLE_RATE, effects, engine, footswitch, rig

#: Each fault a check here has to catch.
PLANTS = (
    "nobypass",   # the switch is ignored: the effect still plays
    "nomidi",     # the MIDI switch presses nothing
    "noknob",     # a knob moves on the screen and never reaches the effect
    "nosave",     # the effect and its knobs are never written
    "readsboards",  # the old four-pedal boards are read for the effect
    "forgets",    # a rebuilt effect starts from its patch, not its knobs
    "leaks",      # a replaced effect is never let go
    "countspump",  # a copy is timed with the pump's share left in
    "keepsshare",  # measure() itself leaves the pump's share in what it returns
)

plant = None
if "--plant" in sys.argv:
    plant = sys.argv[sys.argv.index("--plant") + 1]
    if plant not in PLANTS:
        raise SystemExit("no plant %r" % plant)

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL %s%s" % (what, " (plant: %s)" % plant if plant else ""))


# ---- the planted faults -----------------------------------------------------

if plant == "nobypass":
    rig.Rig.set_bypass = lambda self, bypassed: None
    rig.Rig.toggle_bypass = lambda self: self.engine.bypassed
elif plant == "nomidi":
    footswitch.Switches.handle = lambda self, status, d1, d2, now=None: None
elif plant == "countspump":
    effects._pump_share = lambda: 0.0
elif plant == "keepsshare":
    # measure() itself, with the pump's share left in what it returns.
    _src = open(effects.__file__).read()
    _fn = _src[_src.index("def measure("):_src.index("\ndef _app_file")]
    assert "(1 - shared)" in _fn
    exec(_fn.replace("(1 - shared)", "1"), effects.__dict__)
elif plant == "noknob":
    effects.Pedal.set = lambda self, key, value: None
elif plant == "nosave":
    rig.Rig.save = lambda self: None
elif plant == "readsboards":
    _read = rig.Rig._read

    def read(self):
        folder = self.settings.rsplit("/", 1)[0] + "/boards"
        if isdir(folder):
            for name in sorted(os.listdir(folder)):
                try:
                    with open(folder + "/" + name) as f:
                        return json.load(f).get("effect")
                except ValueError:
                    pass
        return _read(self)

    rig.Rig._read = read
elif plant == "forgets":
    _build = effects.Pedal.build

    def build(self, source):
        keep = self.macros
        self.macros = [float(v) for v in effects.effect_class(self.name).PATCHES[self.patch or 0][1]]
        try:
            return _build(self, source)
        finally:
            self.macros = keep

    effects.Pedal.build = build
elif plant == "leaks":
    effects.Pedal.release = lambda self: None

    def set_pedal(self, pedal):
        self.pedal = pedal
        self._rewire([])

    engine.Engine.set_pedal = set_pedal


# ---- stand-ins --------------------------------------------------------------


class Out:
    """An output that keeps the graph, for the script to pull."""

    sample = None
    closed = False

    def play(self, sample):
        self.sample = sample

    def service(self):
        pass

    def close(self):
        self.closed = True


class Live:
    """An input that loops *frames* of stereo samples."""

    kind = "live"
    clocks = 1
    channel_count = CHANNELS
    sample_rate = SAMPLE_RATE

    def __init__(self, left):
        data = array("h", bytes(len(left) * 4))
        for i in range(len(left)):
            data[2 * i] = data[2 * i + 1] = left[i]
        self._data = data

    def source(self):
        return audiocore.RawSample(self._data, channel_count=CHANNELS, sample_rate=SAMPLE_RATE)


TONE_FRAMES = 4800  # 100 ms, a whole number of 480 Hz cycles


def tone(gain):
    return [int(gain * 32767 * math.sin(2 * math.pi * 480 * i / SAMPLE_RATE))
            for i in range(TONE_FRAMES)]


LOUD = 10 ** (-5 / 20)
GUITAR = Live(tone(LOUD))

block = bytearray(BLOCK_FRAMES * CHANNELS * 2)
renderer = pump.OfflineRenderer(len(block))


def make(**kwargs):
    """A rig on a stand-in output."""
    out = Out()
    return out, rig.Rig(out, **kwargs)


def play(r, out, blocks=60):
    """Loop GUITAR through *r* for *blocks* blocks; the samples that played."""
    got = array("h")
    r.engine.listener = lambda samples, lost: got.extend(samples)
    r.engine.set_master(1.0)
    r.engine.set_input(GUITAR)
    r.engine.play()
    for _ in range(blocks):
        renderer.pull_into(out.sample, block)
        r.engine.service()
    r.engine.listener = None
    return got


def differ(a, b):
    """The largest step between two stretches of samples."""
    n = min(len(a), len(b))
    return max(abs(a[i] - b[i]) for i in range(0, n))


def knob(pedal, label):
    return next(d["key"] for d in pedal.parameters() if d["label"] == label)


def exists(path):
    try:
        os.stat(path)
    except OSError:
        return False
    return True


def isdir(path):
    try:
        return bool(os.stat(path)[0] & 0x4000)
    except OSError:
        return False


_made = [0]


def tmpdir():
    """A new folder in the current one, which the test runs in a temporary
    folder of its own."""
    while True:
        _made[0] += 1
        folder = "data%d" % _made[0]
        if not exists(folder):
            os.mkdir(folder)
            return folder


def remove(folder):
    for name in os.listdir(folder):
        p = folder + "/" + name
        if isdir(p):
            remove(p)
        else:
            os.remove(p)
    os.rmdir(folder)


# ---- the checks -------------------------------------------------------------


def effect():
    """Choosing an effect and turning its knobs change what plays."""
    out, r = make()
    plain = play(r, out)
    check(len(plain) > 0 and max(plain) > 0, "the input is heard with no effect")
    r.close()

    out, r = make()
    pedal = r.choose("Overdrive")
    check(r.pedal is pedal and pedal.name == "Overdrive" and pedal.effect is not None,
          "choosing Overdrive puts it in the chain")
    check(r.engine.pedal is pedal, "and the engine has it")
    driven = play(r, out)
    check(differ(plain, driven) > 2000, "Overdrive changes the sound (%d)" % differ(plain, driven))
    r.close()

    # A knob turned reaches the effect and the sound.
    sounds = []
    for value in (0, 127):
        out, r = make()
        pedal = r.choose("Overdrive")
        key = knob(pedal, "Drive")
        r.turn(key, value)
        check(pedal.get(key) == value, "the pedal keeps knob %r at %d" % (key, value))
        check(abs(pedal.effect.get_macro(key) - value) < 1e-3, "the effect has it too (%r)" % pedal.effect.get_macro(key))
        sounds.append(play(r, out))
        r.close()
    check(differ(*sounds) > 1000, "turning Drive from 0 to 127 changes the sound (%d)" % differ(*sounds))

    # A patch moves every knob.
    out, r = make()
    pedal = r.choose("Overdrive")
    if len(pedal.patch_names) > 1:
        r.set_patch(1)
        want = [float(v) for v in effects.effect_class("Overdrive").PATCHES[1][1]]
        check(pedal.patch == 1 and pedal.macros == want, "a patch sets the knobs")
    # Another effect takes the first one's place, and the first is let go.
    first = pedal.effect
    other = r.choose("Chorus")
    check(r.pedal is other and other.name == "Chorus", "another effect replaces it")
    check(pedal.effect is None and first is not None, "the old effect is let go")
    r.close()
    print("ok  choosing an effect, turning a knob, a patch, replacing it")


def bypass():
    """Bypassed, the input reaches the output as it would with no effect."""
    out, r = make()
    nothing = play(r, out)
    r.close()

    out, r = make()
    r.choose("Overdrive")
    on = play(r, out)
    check(differ(nothing, on) > 2000, "the effect is in the path to start with")
    r.close()

    out, r = make()
    r.choose("Overdrive")
    check(r.toggle_bypass() is True and r.bypassed and r.pedal.effect is None,
          "the switch takes the effect out of the signal path")
    off = play(r, out)
    check(len(off) == len(nothing) and differ(off, nothing) == 0,
          "bypassed, what plays is exactly what plays with no effect (%d)" % differ(off, nothing))
    # And that is the input: the master at full scale and a DC blocker that
    # takes nothing from 480 Hz.
    peak_in = max(tone(LOUD))
    peak_out = max(off[len(off) // 2:])
    check(abs(peak_out - peak_in) <= 0.01 * peak_in,
          "and it is the input (peak %d for %d)" % (peak_out, peak_in))
    pedal = r.pedal
    r.set_bypass(False)
    back = play(r, out)
    check(not r.bypassed and pedal.effect is not None, "the switch puts the effect back")
    check(differ(back, nothing) > 2000, "and it plays again")
    # Choosing another effect while bypassed leaves it bypassed.
    r.set_bypass(True)
    r.choose("Chorus")
    check(r.bypassed and r.pedal.effect is None, "a new effect chosen while bypassed stays out of the path")
    r.close()
    print("ok  bypass is the input, unchanged, and back")


def midi():
    """The foot controller's switch."""
    seen = []
    out, r = make(on_bypass=seen.append)
    r.choose("Overdrive")
    # Out of the box: program change 0 on channel 1.
    r.switches.feed(b"\xc0\x00", 0)
    check(r.bypassed and seen == [True], "program change 0 bypasses the effect (%r)" % seen)
    r.switches.feed(b"\xc0\x00", 100)
    check(not r.bypassed and seen == [True, False], "and the next one brings it back (%r)" % seen)
    r.switches.feed(b"\xc0\x01\xc1\x00\xb0\x14\x7f", 200)
    check(not r.bypassed, "other messages press nothing")
    # Learn a controller change, momentary: down and up is one press.
    r.switches.learn(0)
    r.switches.feed(b"\xb0\x14\x7f", 1000)
    check(r.switches.learning is None and r.switches.slots == [["cc", 0, 20]],
          "one press learns the switch (%r)" % (r.switches.slots,))
    check(not r.bypassed, "learning presses nothing")
    r.switches.feed(b"\xb0\x14\x7f", 5000)
    r.switches.feed(b"\xb0\x14\x00", 5100)
    check(r.bypassed, "a momentary switch is one press, down and up")
    r.switches.feed(b"\xc0\x00", 6000)
    check(r.bypassed, "the old program change no longer does")
    r.switches.feed(b"\xb0\x14\x00", 9000)  # latching: the next press sends 0
    check(not r.bypassed, "a latching switch's second press counts")
    r.close()
    print("ok  the MIDI switch: out of the box, learned, momentary, latching")


def kept():
    """The effect, its knobs and the MIDI switch come back next run."""
    folder = tmpdir()
    effect_file = folder + "/effect.json"
    switch_file = folder + "/switch.json"
    out, r = make(settings=effect_file, midi=switch_file)
    r.start("Overdrive")
    check(r.pedal.name == "Overdrive", "a first run opens on the effect it was given")
    r.choose("Chorus")
    key = r.pedal.parameters()[0]["key"]
    r.turn(key, 99)
    r.switches.learn(0)
    r.switches.feed(b"\xb0\x15\x7f", 0)
    r.close()
    check(exists(effect_file), "closing writes the effect file")

    out, r = make(settings=effect_file, midi=switch_file)
    r.start("Overdrive")
    check(r.pedal.name == "Chorus", "the next run opens on the effect last chosen (%s)" % r.pedal.name)
    check(r.pedal.get(key) == 99, "with its knob where it was (%r)" % r.pedal.get(key))
    check(abs(r.pedal.effect.get_macro(key) - 99) < 1e-3, "and the effect has it")
    check(r.switches.slots == [["cc", 0, 21]], "the learned MIDI switch comes back (%r)" % (r.switches.slots,))
    check(not r.bypassed, "bypass is not kept: it opens with the effect on")
    r.close()

    # What the file holds is only what Stompbox wrote.
    with open(effect_file) as f:
        saved = json.load(f)
    check(saved["effect"]["name"] == "Chorus", "the file names the effect")

    # An effect this build doesn't carry, or a damaged file, opens on the default.
    with open(effect_file, "w") as f:
        json.dump({"effect": {"name": "NoSuchEffect", "macros": [1]}}, f)
    out, r = make(settings=effect_file, midi=switch_file)
    r.start("Overdrive")
    check(r.pedal.name == "Overdrive", "an unknown effect is passed over")
    r.close()
    with open(effect_file, "w") as f:
        f.write("{not json")
    out, r = make(settings=effect_file, midi=switch_file)
    r.start("Overdrive")
    check(r.pedal.name == "Overdrive", "a damaged file is passed over")
    r.close()
    remove(folder)
    print("ok  the effect, its knobs and the MIDI switch are kept")


def old_boards():
    """The old four-pedal Stompbox's boards, in boards/, are neither read nor changed."""
    folder = tmpdir()
    os.mkdir(folder + "/boards")
    old = {"Lead.json": json.dumps({"name": "Lead", "effect": {"name": "Fuzz", "macros": [3]},
                                    "pedals": [{"name": "Fuzz"}]}),
           "Crunch.json": "not even json"}
    for name, text in old.items():
        with open(folder + "/boards/" + name, "w") as f:
            f.write(text)
    out, r = make(settings=folder + "/effect.json", midi=folder + "/switch.json")
    r.start("Overdrive")
    check(r.pedal.name == "Overdrive", "the old boards don't choose the effect (%s)" % r.pedal.name)
    r.choose("Chorus")
    r.save()
    r.close()
    check(sorted(os.listdir(folder + "/boards")) == sorted(old), "no board is added or removed")
    for name, text in old.items():
        with open(folder + "/boards/" + name) as f:
            check(f.read() == text, "%s is as it was" % name)
    check(exists(folder + "/effect.json") and not exists(folder + "/boards/effect.json"),
          "the effect is kept beside boards/, not in it")
    remove(folder)
    print("ok  the old boards are left alone")


def too_much():
    """A board that can't keep up with an effect refuses it and keeps what it had."""
    out, r = make(enforce=True)
    loads = {"Overdrive": 0.2, "Chorus": 2.0}
    r._measure = lambda name: loads[name]
    r.choose("Overdrive")
    try:
        r.choose("Chorus")
    except rig.TooMuch:
        refused = True
    else:
        refused = False
    check(refused, "a board refuses an effect it can't keep up with")
    check(r.pedal.name == "Overdrive" and r.pedal.effect is not None, "and keeps the one it had")
    r.close()
    print("ok  an effect too heavy for the board is refused")


def measure_shares_the_pump():
    """Timing a copy while the pump plays leaves out the pump's share."""

    class Pump:
        def __init__(self, duty):
            self.duty = duty
            self.on = True
            self.busy = self.audio = 0

        def available(self, feature=None):
            return self.on

        def health(self):
            # Every look is a tenth of a second on.
            self.audio += 100000
            self.busy += int(100000 * self.duty)
            return {"running": self.on, "busy_us": self.busy, "audio_us": self.audio}

    real = effects.pump
    try:
        fake = effects.pump = Pump(0.4)
        fake.on = False
        check(effects._pump_share() == 0.0, "no pump playing, nothing to leave out")
        fake.on = True
        effects.graph_changed()
        got = effects._pump_share()
        check(abs(got - 0.4) < 0.01, "a pump that takes 0.4 leaves out 0.4 (%r)" % got)
        # A copy ran: the pump's busy time over it counts the moments the copy
        # held the processor, so that stretch is not what it takes.
        fake.duty = 0.9
        effects._pump_mark()
        got = effects._pump_share()
        check(abs(got - 0.4) < 0.01, "a stretch with a copy in it doesn't move it (%r)" % got)
        fake.duty = 1.0
        effects.graph_changed()
        check(effects._pump_share() <= 0.95, "a pump that takes it all still leaves some")
        # measure() itself, with the clock held still so nothing depends on
        # how fast this machine is: a copy that "takes" two seconds of real
        # time reads as 0.6 of what it does with no pump, for a pump at 0.4.
        real_clock = effects._now_s, effects._since_s
        try:
            effects._now_s = lambda: 0
            effects._since_s = lambda t0: 2.0
            fake.duty = 0.4
            fake.on = False
            effects.graph_changed()
            alone = effects.measure(effects.names()[0])
            fake.on = True
            effects.graph_changed()
            beside = effects.measure(effects.names()[0])
        finally:
            effects._now_s, effects._since_s = real_clock
        if alone is None or beside is None:
            print("skip  this build can't pull a source by hand")
        else:
            check(abs(beside / alone - 0.6) < 0.01,
                  "measure() leaves the pump's 0.4 out of a copy's time (%r beside, %r alone)" % (beside, alone))
    finally:
        effects.pump = real
    print("ok  a copy is timed without the pump's own share")


def nothing_fits():
    """A board that can't keep up with even the first effect still opens,
    with the effect bypassed and a note saying why."""
    folder = tmpdir()
    with open(folder + "/effect.json", "w") as f:
        json.dump({"effect": {"name": "Chorus"}}, f)
    out, r = make(enforce=True, settings=folder + "/effect.json")
    r._measure = lambda name: 2.0
    r.start("Overdrive")
    check(r.pedal is not None and r.pedal.name == "Overdrive", "it opens on the first effect (%r)" % r.pedal)
    check(r.bypassed, "with that effect bypassed")
    check(r.note and "bypassed" in r.note, "and a note to show (%r)" % r.note)
    r.close()
    remove(folder)
    print("ok  a board that fits no effect still opens, bypassed")


if sys.implementation.name == "circuitpython" and not (pump.available("OfflineRenderer") and pump.available("tap")):
    print("skip  no pump to attach a tap to")
else:
    effect()
    bypass()
    midi()
    kept()
    old_boards()
    too_much()
    measure_shares_the_pump()
    nothing_fits()
if failures:
    print("%d failed" % len(failures))
    sys.exit(1)
print("all passed")
