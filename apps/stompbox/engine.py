# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The engine: live input -> one effect -> master -> output.

    live input --> input mixer --> effect --> master mixer --> DC blocker
        --> output

Every node is an audiodsp node; Python builds the graph and moves knobs. A
bypassed effect is left out of the graph, as a true-bypass switch takes a pedal
out of the circuit. An audioeffects effect is wired to its source when it is
built, so choosing an effect, bypassing it or bringing it back builds it again,
and the master voice moves to the new end of the chain before the old effect is
let go.

Where the pump plays the output, a tap copies what it sends. `Engine.service`
reads the tap once and hands the audio to the level meter, and to ``listener``
while there is one.
"""

from array import array

from audiodev import pump

try:
    import audiotone
except ImportError:
    audiotone = None

from . import CHANNELS, SAMPLE_RATE
from .effects import graph_changed, mixer
from .meter import Level

# A high-pass this low is inaudible on a guitar (its lowest string is 82 Hz)
# and takes out any offset an effect leaves at an extreme setting, which a
# speaker can only heat.
DC_BLOCK_HZ = 5

# The tap holds 85 ms for the meter, which is read every 10 ms, so a slow
# moment on the screen loses none of it.
METER_FRAMES = 4096


class Engine:
    def __init__(self, output, channels=CHANNELS):
        self.output = output
        self.input = None
        #: The `effects.Pedal` in the chain, or None.
        self.pedal = None
        #: True takes the pedal out of the signal path.
        self.bypassed = False
        self.playing = False
        self.master = 0.8
        #: Called with each stretch of what was played, signed 16-bit samples
        #: of every channel together, and the bytes lost before it.
        self.listener = None
        self._in = mixer(channels)
        self._out = mixer()
        self._out.voice[0].level = self.master
        self._tail = self._out
        if audiotone is not None:
            self._dc = audiotone.Biquad(
                mode=audiotone.HIGH_PASS, frequency=DC_BLOCK_HZ, Q=0.707,
                sample_rate=SAMPLE_RATE, channel_count=CHANNELS)
            self._dc.play(self._out)
            self._tail = self._dc
        self._rewire()
        self._started = False
        self._level = Level()
        self._tap = None
        if pump.available("Tap") and pump.available("tap"):
            self._open_tap(METER_FRAMES)

    # -- what plays --------------------------------------------------------

    def set_input(self, inp):
        was = self.playing
        self.stop()
        old, self.input = self.input, inp
        if old is not None and old is not inp and hasattr(old, "close"):
            # A live input holds a device, and between two clocks a thread.
            old.close()
        if inp is not None:
            channels = getattr(inp, "channel_count", CHANNELS)
            if channels != self._in.channel_count:
                previous = self._in
                self._in = mixer(channels)
                self._rewire()
                previous.deinit()
        if was:
            self.play()

    # -- the effect --------------------------------------------------------

    def set_pedal(self, pedal):
        """Put *pedal* in the chain in place of the one there, which is let go."""
        old, self.pedal = self.pedal, pedal
        self._rewire([old] if old is not None and old is not pedal else [])

    def set_bypass(self, bypassed):
        """Take the effect out of the signal path, or put it back."""
        bypassed = bool(bypassed)
        if bypassed == self.bypassed:
            return
        self.bypassed = bypassed
        self._rewire()

    def channels(self):
        """Channels reaching the effect."""
        return self._in.channel_count

    def _rewire(self, gone=()):
        """Build the effect again on whatever now feeds it, move the master
        voice to the new end, and only then let the old effect go: the pump
        may be pulling it until the voice moves."""
        old = [p.effect for p in gone if p.effect is not None]
        for p in gone:
            p.effect = None
        tail = self._in
        p = self.pedal
        if p is not None:
            if p.effect is not None:
                old.append(p.effect)
                p.effect = None
            if not self.bypassed:
                tail = p.build(tail)
        self._out.voice[0].play(tail)
        graph_changed()
        for fx in old:
            fx.deinit()

    def set_output(self, output):
        """Play through *output* from now on: the old one is closed, and what
        was playing carries on there."""
        old, self.output = self.output, output
        started, self._started = self._started, False
        if old is not output:
            old.close()
        if started:
            self._start_output()

    def _start_output(self):
        if not self._started:
            self.output.play(self._tail)
            self._started = True

    # -- transport ---------------------------------------------------------

    def play(self):
        if self.input is None:
            return
        self._in.voice[0].play(self.input.source(), loop=True)
        self.playing = True
        self._start_output()

    def stop(self):
        self._in.voice[0].stop()
        self.playing = False

    def set_master(self, level):
        self.master = max(0.0, min(1.0, float(level)))
        self._out.voice[0].level = self.master

    def service(self):
        """Call from the app's loop: keeps the output fed where Python feeds
        it, and the meter reading."""
        if self.input is not None and hasattr(self.input, "service"):
            self.input.service()  # a browser's microphone, before it's played
        self.output.service()
        if self.playing and not self._in.voice[0].playing:
            self.playing = False
        self._hear()

    # -- what went out: the meter ------------------------------------------

    def _open_tap(self, frames):
        self._tap = pump.Tap(frames=frames, channel_count=CHANNELS)
        pump.tap(self._tap)
        stats = self._tap.stats()
        self._seen = stats[0]
        self._heard = array("h", bytes(stats[4]))

    def _hear(self):
        """Read what the pump has sent since the last call, once, for the
        meter and the listener."""
        tap = self._tap
        if tap is None:
            return
        # The tap hands back its newest audio, and the pump can add a block
        # between asking how much there is and reading it. A read counts only
        # if the count is the same on both sides of it, so it ends where the
        # count says and joins on to the last one.
        for _ in range(4):
            written = tap.stats()[0]
            new = (written - self._seen) & 0xFFFFFFFF
            if not new:
                return
            room = len(self._heard) * 2
            lost = 0
            if new > room:
                lost = new - room
                new = room
            n = tap.readinto(memoryview(self._heard)[:new // 2])
            if tap.stats()[0] == written:
                break
        else:
            return  # the next call picks up from the same place
        if not n:  # already read at this count: the next block brings more
            return
        self._seen = written
        samples = memoryview(self._heard)[:n // 2]
        self._level.feed(samples)
        if self.listener is not None:
            self.listener(samples, lost)

    def level(self):
        """``(level, clipped)`` for what has played since the last call.

        The level is the peak at the effect's output as a share of full
        scale, 0.0 to 1.0, whatever the master is set to, and ``clipped`` is
        True when it came within half a decibel of full scale. Both are
        zero where no pump plays the output, as there is nothing to tap.
        """
        return self._level.read(self.master)

    def close(self):
        if self._tap is not None:
            self._tap = None
            pump.tap(None)
        self.stop()
        self.output.close()
        if self.input is not None and hasattr(self.input, "close"):
            self.input.close()
        # The master voice lets go of the chain before the effect goes.
        self._out.voice[0].stop()
        if self.pedal is not None:
            self.pedal.release()

    def latency(self):
        """(total ms, held ms, device periods ms) for a live input on a
        speaker the pump writes, or None where there is nothing to measure.

        Held is what the software path holds at this moment: the
        microphone's backlog, the ring between two clocks, and the speaker's
        queue. The periods are the device engine's, one each side."""
        inp, out = self.input, self.output
        if inp is None or not hasattr(inp, "held_frames") \
                or not hasattr(out, "held_frames"):
            return None
        held = inp.held_frames() + out.held_frames()
        periods = inp.period_frames() + out.period_frames()
        ms = 1000 / SAMPLE_RATE
        return (held + periods) * ms, held * ms, periods * ms
