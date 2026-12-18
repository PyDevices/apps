# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""MultiFX's level meter, clip light and pedal chain, on the real engine and
the real pump.

    python tests/multifx_check.py [--plant NAME]

Runs on CPython and unix MicroPython with audiodsp, audioeffects, audiodev
and this repository's root on the path. CircuitPython checks the graph and
meter without a pump. The engine gets a stand-in output that keeps
the graph it was given, and inputs made here: a quiet tone, a loud one, one
flattened at full scale. The meter is checked with no pedal on the board, so
the input reaches it unchanged. The chain is checked with real audioeffects
pedals: a switched-off pedal leaves the sound exactly as if it weren't
there, a moved pedal keeps its knobs, the board holds four, and a board
saved and read back is the same board. The script pulls the graph through
the pump, as a speaker would.

``--plant`` breaks the meter one way, and the run must then fail: see `PLANTS`.
Prints ``all passed``, or ``FAIL`` lines and exit status 1.
"""

import math
import sys
from array import array

import audiocore
from audiodev import pump

# lib/ goes ahead of this folder, whose applibs.app tests would hide the real
# applibs.app that MultiFX reads its guitar set through.
sys.path.insert(0, __file__.rsplit("/", 2)[0] + "/lib")

from apps.multifx import BLOCK_FRAMES, CHANNELS, SAMPLE_RATE, effects, engine, footswitch, inputs, meter, presets, wavfile

#: Each fault a check here has to catch.
PLANTS = (
    "noclip",    # the clip light never comes on
    "nomaster",  # the meter reads the level after the master, not before it
    "sparse",    # the meter looks at one sample in forty
    "mono",      # the meter reads the two channels' sum
    "stays",     # a new output is never handed the graph
    "keeps_old", # the old output is left open
    "nobypass",  # the footswitch is ignored: an off pedal still plays
    "forgets",   # a rebuilt pedal starts from its patch, not its knobs
    "fifth",     # the board takes a fifth pedal
    "leaks",     # a replaced pedal's effect is never let go
    "nosave",    # a saved board comes back without its knob values
    "nolatch",   # a latching switch's second press is taken for a release
    "doubles",   # a momentary switch's release is taken for a second press
    "nolearn",   # learning keeps the first switch for every pedal
    "nodefault", # no switch works until one is learned
    "nomic",     # a browser's microphone is never moved into the graph
    "keepsshare",  # measure() leaves the pump's share in what it returns
    "lags",      # a stall's backlog is kept, so the delay grows behind the guitar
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

if plant == "noclip":
    _read = meter.Level.read

    def read(self, master=1.0):
        return _read(self, master)[0], False

    meter.Level.read = read
elif plant == "nomaster":
    engine.Engine.level = lambda self: self._level.read(1.0)
elif plant == "sparse":
    _feed = meter.Level.feed
    meter.Level.feed = lambda self, samples: _feed(self, array("h", [samples[i] for i in range(0, len(samples), 40)]))
elif plant == "mono":
    _feed = meter.Level.feed
    meter.Level.feed = lambda self, samples: _feed(
        self, array("h", [(samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)]))


elif plant == "nobypass":
    engine.Engine.set_on = lambda self, index, on: None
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
elif plant == "fifth":
    engine.MAX_PEDALS = 5
elif plant == "leaks":
    effects.Pedal.release = lambda self: None
    _rewire = engine.Engine._rewire

    def rewire(self, start, gone=()):
        return _rewire(self, start, ())

    engine.Engine._rewire = rewire
elif plant == "nosave":
    _state = effects.Pedal.state
    effects.Pedal.state = lambda self: dict(_state(self), macros=None)
elif plant == "nolatch":
    footswitch.RELEASE_MS = 10 ** 9
elif plant == "doubles":
    footswitch.RELEASE_MS = -1
elif plant == "nolearn":
    _learn = footswitch.Switches._learn

    def learn(self, msg, now):
        i = self.learning
        got = _learn(self, msg, now)
        if i:
            self.slots[i] = self.slots[0]
        return got

    footswitch.Switches._learn = learn
elif plant == "nomic":
    inputs.BrowserInput.service = lambda self: 0
elif plant == "lags":
    _browser_init = inputs.BrowserInput.__init__

    def _keeps_all(self, *args, **kwargs):
        _browser_init(self, *args, **kwargs)
        self.limit = 1 << 30

    inputs.BrowserInput.__init__ = _keeps_all
elif plant == "keepsshare":
    # measure() itself, with the pump's share left in what it returns.
    _src = open(effects.__file__).read()
    _fn = _src[_src.index("def measure("):_src.index("\ndef _app_file")]
    assert "(1 - shared)" in _fn
    exec(_fn.replace("(1 - shared)", "1"), effects.__dict__)
elif plant == "nodefault":
    footswitch.DEFAULT = [None] * footswitch.SLOTS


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


class RacingTap:
    """A tap whose pump sends one more block just before every third read."""

    def __init__(self, tap, send):
        self._tap = tap
        self._send = send
        self._reads = 0

    def stats(self):
        return self._tap.stats()

    def readinto(self, buf):
        self._reads += 1
        if self._reads % 3 == 0:
            self._send()
        return self._tap.readinto(buf)


class Tone:
    """A stand-in input that loops *frames* of stereo samples."""

    kind = "test"

    def __init__(self, left, right=None):
        right = left if right is None else right
        data = array("h", bytes(len(left) * 4))
        for i in range(len(left)):
            data[2 * i] = left[i]
            data[2 * i + 1] = right[i]
        self._data = data
        self.seconds = len(left) / SAMPLE_RATE

    def source(self):
        return audiocore.RawSample(self._data, channel_count=CHANNELS, sample_rate=SAMPLE_RATE)


TONE_FRAMES = 4800  # 100 ms, a whole number of 480 Hz cycles


def tone(gain):
    """480 Hz at *gain* of full scale; past 1.0 its tops are flattened there."""
    out = []
    for i in range(TONE_FRAMES):
        v = int(gain * 32767 * math.sin(2 * math.pi * 480 * i / SAMPLE_RATE))
        out.append(max(-32767, min(32767, v)))
    return out


SILENCE = [0] * TONE_FRAMES
QUIET = 10 ** (-39 / 20)
LOUD = 10 ** (-5 / 20)


def without_pump():
    """CircuitPython plays the graph itself and has no output tap."""
    out = Out()
    eng = engine.Engine(out)
    eng.set_input(Tone(tone(QUIET)))
    eng.play()
    eng.service()
    check(out.sample is not None, "the graph reaches the output without a pump")
    check(eng.level() == (0.0, False), "the meter stays quiet without a tap")
    eng.close()
    check(out.closed, "close releases the output without a tap")
    print("ok  playback and a silent meter without a pump")


def play(eng, out, inp, ms=200):
    """Loop *inp* through the engine for *ms*, read as the app's tick reads it.

    Returns ``(level, clipped)`` over the second half, once the input's start
    has passed through the DC blocker.
    """
    eng.set_input(inp)
    eng.play()
    blocks = ms * SAMPLE_RATE // (1000 * BLOCK_FRAMES)
    for i in range(blocks):
        renderer.pull_into(out.sample, block)
        eng.service()
        if i == blocks // 2:
            eng.level()
    return eng.level()


def db(level):
    return 20 * math.log10(level) if level > 0 else -100.0


def near(level, want_db, within=0.3):
    return abs(db(level) - want_db) <= within


def main():
    out = Out()
    eng = engine.Engine(out)
    eng.set_board([])  # no pedals: the input reaches the meter unchanged
    check(eng.level() == (0.0, False), "before anything plays the meter reads nothing")

    for master in (0.8, 0.25, 1.0):
        eng.set_master(master)
        at = "master at %d%%" % (master * 100)
        # Under a low master a quiet tone is under a hundred steps tall, so it reads within a decibel.
        level, clipped = play(eng, out, Tone(tone(QUIET)))
        check(near(level, -39, 1.0) and not clipped, "%s: a quiet tone reads -39 dB and no clip (%.1f dB, %r)" % (at, db(level), clipped))
        check(meter.steps(level) == 4, "%s: that lights 4 of the bar's %d steps (%d)" % (at, meter.STEPS, meter.steps(level)))
        level, clipped = play(eng, out, Tone(tone(LOUD)))
        check(near(level, -5) and not clipped, "%s: a loud tone reads -5 dB and no clip (%.1f dB, %r)" % (at, db(level), clipped))
        check(meter.steps(level) == 21, "%s: that lights 21 steps (%d)" % (at, meter.steps(level)))
        level, clipped = play(eng, out, Tone(tone(0.9)))
        check(near(level, -0.9) and not clipped, "%s: a tone 0.9 dB under full scale doesn't clip (%.1f dB, %r)" % (at, db(level), clipped))
        level, clipped = play(eng, out, Tone(tone(1.5)))
        check(clipped and near(level, 0), "%s: a tone flattened at full scale clips (%.1f dB, %r)" % (at, db(level), clipped))
        check(meter.steps(level) == meter.STEPS, "%s: and fills the bar (%d)" % (at, meter.steps(level)))
        print("ok  %-14s quiet, loud, nearly full and flattened tones read right" % at)

    eng.set_master(0.8)
    level, clipped = play(eng, out, Tone(SILENCE, tone(1.5)))
    check(clipped, "a clip on the right channel alone lights the light (%.1f dB, %r)" % (db(level), clipped))
    level, clipped = play(eng, out, Tone(tone(1.5), [-v for v in tone(1.5)]))
    check(clipped, "a clip with the two channels out of phase lights it (%.1f dB, %r)" % (db(level), clipped))
    one = list(SILENCE)
    one[1237] = 32767
    level, clipped = play(eng, out, Tone(one))
    check(clipped, "one sample at full scale lights it (%.1f dB, %r)" % (db(level), clipped))
    level, clipped = play(eng, out, Tone(SILENCE))
    check(level == 0.0 and not clipped, "silence reads nothing again (%r, %r)" % (level, clipped))
    check(eng.level() == (0.0, False), "a read with nothing new played reads nothing")
    eng.set_master(0.0)
    check(play(eng, out, Tone(tone(1.5))) == (0.0, False), "with the master at 0 the meter reads nothing")
    eng.set_master(0.8)
    print("ok  one channel, out of phase, a single sample, silence")

    # A tick that comes late brings more than the tap holds: the meter reads the newest.
    eng.set_input(Tone(tone(1.5)))
    eng.play()
    for _ in range(4 * engine.METER_FRAMES // BLOCK_FRAMES):
        renderer.pull_into(out.sample, block)
    eng.service()
    level, clipped = eng.level()
    check(clipped, "after a late tick the meter reads what played last (%.1f dB, %r)" % (db(level), clipped))

    # The recorder and the meter share the tap, and neither takes the other's audio.
    path = "multifx_check.wav"
    eng.set_input(Tone(tone(LOUD)))
    eng.play()
    eng.service()
    eng.level()
    eng.record(path)
    blocks = 40
    for _ in range(blocks):
        renderer.pull_into(out.sample, block)
        eng.service()
    level, clipped = eng.level()
    frames = eng.stop_recording()
    check(frames == blocks * BLOCK_FRAMES, "a recording holds every frame played (%r of %d)" % (frames, blocks * BLOCK_FRAMES))
    check(near(level, -5) and not clipped, "the meter reads while a recording runs (%.1f dB)" % db(level))
    level, clipped = play(eng, out, Tone(tone(1.5)))
    check(clipped, "and after it stops (%.1f dB, %r)" % (db(level), clipped))

    # The pump adds a block between the count and the read: the take runs on unbroken.
    eng.set_input(Tone(tone(LOUD)))
    eng.play()
    eng.service()
    eng.record(path)
    eng._tap = RacingTap(eng._tap, lambda: renderer.pull_into(out.sample, block))
    for _ in range(blocks):
        renderer.pull_into(out.sample, block)
        eng.service()
    eng.stop_recording()
    pcm = wavfile.read(path)[2]
    steepest = max(abs(pcm[i] - pcm[i - 2]) for i in range(2, len(pcm), 2))
    limit = 1.2 * LOUD * 32767 * 2 * math.pi * 480 / SAMPLE_RATE
    check(steepest <= limit, "a block arriving during a read leaves no splice (a step of %d, at most %d)" % (steepest, limit))
    import os

    os.remove(path)
    print("ok  a late tick, a recording beside the meter, and a block arriving during a read")

    # Another speaker is chosen while it plays: the graph moves there and the
    # one it left is closed.
    if plant == "stays":
        engine.Engine._start_output = lambda self: None
    if plant == "keeps_old":
        Out.close = lambda self: None
    first, second = eng.output, Out()
    eng.set_output(second)
    check(second.sample is first.sample and second.sample is not None,
          "the graph plays on the new output")
    check(first.closed, "the output it left is closed")
    check(eng.output is second, "the engine's output is the new one")
    print("ok  a new output takes the graph")
    tap = eng._tap
    eng.close()
    seen = tap.stats()[0]
    renderer.pull_into(Tone(SILENCE[:BLOCK_FRAMES]).source(), block)
    check(tap.stats()[0] == seen, "close lets go of the pump's tap")


def render(pedals, inp, blocks=60):
    """What a fresh engine with *pedals* plays from *inp*, as samples."""
    out = Out()
    eng = engine.Engine(out)
    eng.set_board(pedals)
    eng.set_input(inp)
    eng.play()
    path = "multifx_chain.wav"
    eng.record(path)
    for _ in range(blocks):
        renderer.pull_into(out.sample, block)
        eng.service()
    eng.stop_recording()
    eng.close()
    got = wavfile.read(path)[2]
    import os

    os.remove(path)
    return got


def chain():
    """The pedals: bypass, order, knobs, the board's size and saved boards."""
    guitar = Tone(tone(LOUD))

    check(effects.pedal_channels("Distortion", 1) == 1 and
          effects.pedal_channels("Reverb", 1) == 2 and
          effects.pedal_channels("DigitalDelay", 2) == 2, "Lead goes stereo at Reverb")
    # The native mixer can duplicate mono into stereo. The desktop Python
    # mixer requires matching channels and the app always gives it stereo.
    if sys.implementation.name == "micropython":
        out = Out()
        eng = engine.Engine(out, channels=1)
        lead = [effects.Pedal(name) for name in ("Distortion", "CabinetSim", "DigitalDelay", "Reverb")]
        eng.set_board(lead)
        regular = lead[0].effect._oversample
        check(regular == 4, "an ordinary mono board keeps the default drive")
        for pedal in lead:
            pedal.live_lead = True
        eng.set_board(lead)
        check(lead[0].effect._oversample == 2, "the live Lead starter uses twice the sample rate")
        check(not effects.Pedal.from_state(lead[0].state()).live_lead, "a saved pedal keeps its normal drive")
        check(out.sample is None, "editing a silent board leaves the output closed")
        check([p.effect.output.channel_count for p in lead] == [1, 1, 1, 2],
              "Lead goes stereo at Reverb")
        lines, taps = lead[3].effect._cut(0, 1.0)
        check(len(lines) == 12 and len(taps) == 24 and list(taps[::4]) == [0, 0, 0, 1, 1, 1],
              "the live plate keeps both halves of its tank and three taps on each side")
        eng.move(3, 1)
        check([p.effect.output.channel_count for p in eng.pedals] == [1, 2, 2, 2],
              "pedals after Reverb stay stereo")
        eng.set_on(1, False)
        check(eng.pedals[3].effect.output.channel_count == 1, "bypassing Reverb keeps the delay mono")
        eng.set_input(guitar)
        check(eng.pedals[0].effect.output.channel_count == 2, "switching to a stereo input restores stereo")
        check(eng.pedals[0].effect._oversample == regular, "stereo inputs use the default drive")
        eng.play()
        check(out.sample is not None, "playing starts the output")
        eng.close()

    # A pedal switched off leaves the sound as if it weren't on the board.
    od = effects.Pedal("Overdrive")
    dd = effects.Pedal("DigitalDelay")
    out = Out()
    eng = engine.Engine(out)
    eng.set_board([od, dd])
    check(od.effect is not None and dd.effect is not None, "both pedals are built")
    first = od.effect
    eng.set_on(0, False)
    check(od.effect is None, "a pedal switched off is out of the graph")
    check(first._deinited if hasattr(first, "_deinited") else True,
          "and its effect is let go")
    eng.close()
    alone = render([effects.Pedal("DigitalDelay")], guitar)
    bypassed = render([effects.Pedal("Overdrive", on=False), effects.Pedal("DigitalDelay")], guitar)
    check(bytes(bypassed) == bytes(alone), "Overdrive off plays exactly what DigitalDelay alone does")
    on = render([effects.Pedal("Overdrive"), effects.Pedal("DigitalDelay")], guitar)
    check(bytes(on) != bytes(alone), "Overdrive on changes the sound")

    # The footswitch through the engine: off, then on again.
    out = Out()
    eng = engine.Engine(out)
    eng.set_board([effects.Pedal("Overdrive"), effects.Pedal("DigitalDelay")])
    eng.set_on(0, False)
    check(eng.pedals[0].effect is None, "set_on(False) takes the pedal out")
    eng.set_on(0, True)
    check(eng.pedals[0].effect is not None, "set_on(True) puts it back")
    eng.close()

    # A pedal moved, or rebuilt behind a change before it, keeps its knobs.
    out = Out()
    eng = engine.Engine(out)
    a = effects.Pedal("Overdrive")
    b = effects.Pedal("Chorus")
    eng.add(a)
    eng.add(b)
    b.set(0, 101)
    eng.move(1, 0)
    check(eng.pedals[0] is b, "move puts the pedal first")
    check(abs(b.effect.get_macro(0) - 101) < 0.01, "the moved pedal's effect has its knob (%r)" % b.effect.get_macro(0))
    eng.set_on(0, False)
    eng.set_on(0, True)
    check(abs(b.effect.get_macro(0) - 101) < 0.01, "and keeps it through a switch off and on")

    # The board holds four.
    for name in ("Reverb", "Tremolo"):
        eng.add(effects.Pedal(name))
    try:
        eng.add(effects.Pedal("Phaser"))
        check(False, "a fifth pedal is refused")
    except ValueError:
        pass
    check(len(eng.pedals) == 4, "the board holds four (%d)" % len(eng.pedals))

    # A replaced pedal's effect is let go.
    old = eng.pedals[3]
    gone = old.effect
    eng.replace(3, effects.Pedal("Phaser"))
    check(getattr(gone, "_deinited", True) and old.effect is None, "a replaced pedal's effect is let go")

    pedals, missing = presets.pedals({"pedals": [{"name": "NoSuchPedal"}, {"name": "Reverb"}]})
    check(missing == ["NoSuchPedal"] and [p.name for p in pedals] == ["Reverb"],
          "a pedal this build lacks is left out and named")
    # Boards are kept and read through applibs.app, which needs LVGL.
    try:
        import lvgl  # noqa: F401
    except ImportError:
        lvgl = None
        print("SKIP saved and starter boards: this interpreter has no LVGL for applibs.app")
    if lvgl is not None:
        # A board saved and read back is the same board.
        from applibs.app import data as appdata

        appdata.set_root("multifx_check_data")
        presets.save("Check board", eng.pedals)
        back = [b for b in presets.saved() if b["name"] == "Check board"]
        check(len(back) == 1, "the saved board is listed")
        if back:
            pedals, missing = presets.pedals(back[0])
            check(not missing, "nothing is missing from it")
            check([p.name for p in pedals] == [p.name for p in eng.pedals], "the pedals come back in order")
            check(all(p.macros == q.macros for p, q in zip(pedals, eng.pedals)) and pedals[0].macros[0] == 101,
                  "with their knobs")
        check(len(presets.starters()) >= 3, "the starter boards are there")
        for board in presets.starters():
            pedals, missing = presets.pedals(board)
            check(not missing, "starter board %s has every pedal (%r)" % (board["name"], missing))
        import os

        for name in os.listdir("multifx_check_data/multifx/boards"):
            os.remove("multifx_check_data/multifx/boards/" + name)
        os.rmdir("multifx_check_data/multifx/boards")
        os.rmdir("multifx_check_data/multifx")
        os.rmdir("multifx_check_data")
    eng.close()
    print("ok  bypass, order, knobs, four pedals and saved boards")


def switches():
    """A foot controller: learned switches, each kind of message, both ways
    a controller switch can be set."""
    pressed = []
    sw = footswitch.Switches(on_press=pressed.append)
    sw.feed(b"\xc0\x00\xc0\x03\xc1\x00", 0)
    check(pressed == [0, 3], "unlearned, program changes 0-3 on channel 1 are the switches (%r)" % pressed)
    del pressed[:]
    sw.learn(0)
    t = 1000
    # Switch A momentary CC 20, B latching CC 21, C program change 3, D note 60.
    sw.feed(b"\xb0\x14\x7f", t)
    sw.feed(b"\xb0\x14\x00", t + 80)
    sw.feed(b"\xb0\x15\x7f", t + 500)
    sw.feed(b"\xc0\x03", t + 1000)
    sw.feed(b"\x90\x3c\x64", t + 1500)
    sw.feed(b"\x80\x3c\x00", t + 1600)
    check(sw.learning is None, "learning stops after the fourth switch")
    check(sw.slots == [["cc", 0, 20], ["cc", 0, 21], ["pc", 0, 3], ["note", 0, 60]],
          "each pedal learned its own switch (%r)" % (sw.slots,))
    check(pressed == [], "learning presses no pedal (%r)" % pressed)

    t = 10000
    sw.feed(b"\xb0\x14\x7f", t)          # A: down
    sw.feed(b"\xb0\x14\x00", t + 120)    # A: up, soon after
    check(pressed == [0], "a momentary switch is one press, down and up (%r)" % pressed)
    sw.feed(b"\xb0\x15\x00", t + 3000)   # B latching: its next press sends 0
    sw.feed(b"\xb0\x15\x7f", t + 6000)   # and the one after, 127
    check(pressed == [0, 1, 1], "a latching switch is a press each way (%r)" % pressed)
    sw.feed(b"\xc0\x03", t + 7000)
    sw.feed(b"\x90\x3c\x64\x80\x3c\x00", t + 8000)
    check(pressed == [0, 1, 1, 2, 3], "a program change and a note are one press each (%r)" % pressed)
    sw.feed(b"\xf8\xb0\x50\x7f\xfe", t + 9000)
    check(pressed == [0, 1, 1, 2, 3], "clock and other controllers press nothing")

    # Through the engine: switch 1 takes pedal 1 out, and back.
    out = Out()
    eng = engine.Engine(out)
    eng.set_board([effects.Pedal("Overdrive"), effects.Pedal("Chorus")])

    def press(i):  # as the app does: a switch with no pedal under it does nothing
        if i < len(eng.pedals):
            eng.set_on(i, not eng.pedals[i].on)

    sw.on_press = press
    sw.feed(b"\xc0\x03", t + 10000)
    sw.feed(b"\xb0\x14\x7f\xb0\x14\x00", t + 11000)
    check(not eng.pedals[0].on and eng.pedals[0].effect is None, "switch 1 takes pedal 1 off the chain")
    check(eng.pedals[1].on, "switch 3 has no pedal under it and does nothing")
    sw.feed(b"\xb0\x14\x7f\xb0\x14\x00", t + 12000)
    check(eng.pedals[0].on and eng.pedals[0].effect is not None, "and back on")
    eng.close()

    # The map is kept.
    path = "multifx_check_midi.json"
    a = footswitch.Switches(path=path)
    a.learn(0, 1)
    a.feed(b"\xb0\x14\x7f", 0)
    a.feed(b"\xb0\x15\x7f", 50)
    b = footswitch.Switches(path=path)
    check(b.slots == [["cc", 0, 20], ["cc", 0, 21], ["pc", 0, 2], ["pc", 0, 3]],
          "learned switches come back next time, the rest as they were (%r)" % (b.slots,))
    import os

    os.remove(path)
    print("ok  learned switches: momentary, latching, program change, note, kept")


class PageMic:
    """The page's microphone as boarddev hands it over: silent until the
    browser lets the page record, then 1024-frame blocks of a tone as the
    browser's clock delivers them."""

    def __init__(self, gain):
        self.pcm = array("h", bytes(4 * 1024))
        for i in range(1024):
            v = int(gain * 32767 * math.sin(2 * math.pi * 375 * i / SAMPLE_RATE))
            self.pcm[2 * i] = v
            self.pcm[2 * i + 1] = v
        self.pending = bytearray()
        self.closed = False

    def open(self):
        return self

    def deliver(self):
        self.pending += bytes(self.pcm)

    def readinto(self, buf):
        n = min(len(buf), len(self.pending)) // 4 * 4
        buf[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n

    def close(self):
        self.closed = True


def browser():
    """The page's microphone through the board: silent until the browser lets
    the page record, then heard at its level, held by the resampler."""
    import boarddev

    mic = PageMic(10 ** (-12 / 20))
    boarddev.pcm_in = lambda fmt: mic
    out = Out()
    eng = engine.Engine(out)
    eng.set_board([])
    inp = inputs.BrowserInput()
    eng.set_input(inp)
    eng.play()
    for _ in range(40):
        renderer.pull_into(out.sample, block)
        eng.service()
    check(not inp.listening and eng.level()[0] == 0, "before the browser lets the page record, nothing is heard")
    pulled = 0
    for i in range(48000 * 2 // BLOCK_FRAMES):
        renderer.pull_into(out.sample, block)
        pulled += BLOCK_FRAMES
        if pulled >= 1024:  # the browser's clock: a block per 1024 frames
            pulled -= 1024
            mic.deliver()
        eng.service()
        if i == 48000 // BLOCK_FRAMES:
            eng.level()
    level, clipped = eng.level()
    check(inp.listening, "the input knows the page is recording")
    check(near(level, -12, 1.0) and not clipped,
          "the microphone is heard at its own level (%.1f dB)" % db(level))
    check(inp.drift.underruns == 0, "the resampler never runs dry (%d underruns)" % inp.drift.underruns)
    # The page stalls for 640 ms: the output loses that time, and the
    # microphone's blocks arrive all at once when it wakes.
    for _ in range(30):
        mic.deliver()
    eng.service()
    for i in range(48000 // BLOCK_FRAMES):
        renderer.pull_into(out.sample, block)
        pulled += BLOCK_FRAMES
        if pulled >= 1024:
            pulled -= 1024
            mic.deliver()
        eng.service()
    held = (inp._room - inp.ring.space()) // 4
    check(inp.dropped > 0 and held < inp.target * 3 // 2,
          "after a stall the ring is back near its target (%d frames for %d)" % (held, inp.target))
    eng.close()
    check(mic.closed, "closing lets the microphone go")
    print("ok  a browser's microphone: silent until allowed, then heard, no underruns, a stall's backlog let go")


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


# CircuitPython's pump-less builds still render offline (pump.OfflineRenderer
# is there) but have no pump to attach a tap to, so the checks that read the
# tap can't run: take the pump-less path unless both are there.
if sys.implementation.name == "circuitpython" and not (pump.available("OfflineRenderer") and pump.available("tap")):
    without_pump()
else:
    block = bytearray(BLOCK_FRAMES * CHANNELS * 2)
    renderer = pump.OfflineRenderer(len(block))
    main()
    chain()
    switches()
    browser()
    measure_shares_the_pump()
if failures:
    print("%d failed" % len(failures))
    sys.exit(1)
print("all passed")
