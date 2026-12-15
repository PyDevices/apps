# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The engine: input -> up to four pedals -> master -> output.

    clip or live --> input mixer (loop) --> pedal 1 --> ... --> pedal 4
        --> master mixer --> DC blocker --> output

Every node is an audiodsp node; Python builds the graph and moves knobs. A
pedal that is off is left out of the graph, as a true-bypass switch takes it
out of the circuit. An audioeffects effect is wired to its source when it is
built, so adding, removing, moving or switching a pedal builds every pedal
after that point again, and the master voice moves to the new end of the
chain before the old effects are let go.

Where the pump plays the output, a tap copies what it sends. `Engine.service`
reads the tap once and hands the audio to the level meter, and to the recorder
while there is one.
"""

from array import array

from audiodev import pump

try:
    import audiotone
except ImportError:
    audiotone = None

from . import CHANNELS, SAMPLE_RATE
from .effects import mixer, pedal_channels
from .meter import Level

#: The most pedals a board holds.
MAX_PEDALS = 4

# A high-pass this low is inaudible on a guitar (its lowest string is 82 Hz)
# and takes out any offset an effect leaves at an extreme setting, which a
# speaker can only heat.
DC_BLOCK_HZ = 5

# The tap holds 85 ms for the meter, which is read every 10 ms, and a second
# while recording, so a slow moment on the screen loses none of the take.
METER_FRAMES = 4096
RECORD_FRAMES = SAMPLE_RATE


class Engine:
    def __init__(self, output, channels=CHANNELS):
        self.output = output
        self.input = None
        #: The pedals in signal order, `effects.Pedal` each.
        self.pedals = []
        self.loop = True
        self.playing = False
        self.master = 0.8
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
        self._recorder = None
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
                self._rewire(0)
                previous.deinit()
        if was:
            self.play()

    # -- the pedals --------------------------------------------------------

    def add(self, pedal, at=None):
        """Put *pedal* in the chain at *at* (the end if None). Refused with
        ValueError when the board is full."""
        if len(self.pedals) >= MAX_PEDALS:
            raise ValueError("the board holds %d pedals" % MAX_PEDALS)
        at = len(self.pedals) if at is None else max(0, min(at, len(self.pedals)))
        self.pedals.insert(at, pedal)
        self._rewire(at)
        return at

    def replace(self, index, pedal):
        """Swap the pedal at *index* for *pedal*."""
        old = self.pedals[index]
        self.pedals[index] = pedal
        self._rewire(index, [old])

    def remove(self, index):
        old = self.pedals.pop(index)
        self._rewire(index, [old])
        return old

    def move(self, index, to):
        """Move the pedal at *index* to position *to*."""
        to = max(0, min(to, len(self.pedals) - 1))
        if to == index:
            return index
        p = self.pedals.pop(index)
        self.pedals.insert(to, p)
        self._rewire(min(index, to))
        return to

    def set_on(self, index, on):
        """Switch the pedal at *index* on, or out of the chain."""
        p = self.pedals[index]
        if p.on == bool(on):
            return
        p.on = bool(on)
        self._rewire(index)

    def set_board(self, pedals):
        """Replace the whole chain with *pedals*."""
        old = self.pedals
        self.pedals = list(pedals[:MAX_PEDALS])
        self._rewire(0, old)

    def channels_before(self, index):
        """Channels reaching a pedal inserted at this position."""
        channels = self._in.channel_count
        for pedal in self.pedals[:index]:
            if pedal.on:
                channels = pedal_channels(pedal.name, channels)
        return channels

    def load(self):
        """The measured share of real time the pedals that are on take
        together, or None where nothing was measured."""
        loads = [p.load for p in self.pedals if p.on and p.load is not None]
        return sum(loads) if loads else None

    def _rewire(self, start, gone=()):
        """Build every pedal from *start* on again, on whatever now feeds
        it, move the master voice to the new end, and only then let the old
        effects go: the pump may be pulling them until the voice moves."""
        old = [p.effect for p in gone if p.effect is not None]
        for p in gone:
            p.effect = None
        tail = self._in
        for i, p in enumerate(self.pedals):
            if not p.on:
                if p.effect is not None:
                    old.append(p.effect)
                    p.effect = None
                continue
            if i < start and p.effect is not None:
                tail = p.effect.output
                continue
            if p.effect is not None:
                old.append(p.effect)
                p.effect = None
            tail = p.build(tail)
        self._out.voice[0].play(tail)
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
        self._in.voice[0].play(self.input.source(), loop=self.loop)
        self.playing = True
        self._start_output()

    def stop(self):
        self._in.voice[0].stop()
        self.playing = False

    def set_loop(self, on):
        self.loop = bool(on)
        if self.playing:
            self.play()

    def set_master(self, level):
        self.master = max(0.0, min(1.0, float(level)))
        self._out.voice[0].level = self.master

    def service(self):
        """Call from the app's loop: keeps the output fed where Python feeds
        it, the meter reading and the recorder writing."""
        if self.input is not None and hasattr(self.input, "service"):
            self.input.service()  # a browser's microphone, before it's played
        self.output.service()
        if self.playing and not self._in.voice[0].playing:
            self.playing = False
        self._hear()

    # -- what went out: the meter, and a recording for checking --------------

    def _open_tap(self, frames):
        self._tap = pump.Tap(frames=frames, channel_count=CHANNELS)
        pump.tap(self._tap)
        stats = self._tap.stats()
        self._seen = stats[0]
        self._heard = array("h", bytes(stats[4]))

    def _hear(self):
        """Read what the pump has sent since the last call, once, for the
        meter and the recorder."""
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
        if self._recorder is not None:
            self._recorder.take(samples, lost)

    def level(self):
        """``(level, clipped)`` for what has played since the last call.

        The level is the peak at the effect's output as a share of full
        scale, 0.0 to 1.0, whatever the master is set to, and ``clipped`` is
        True when it came within half a decibel of full scale. Both are
        zero where no pump plays the output, as there is nothing to tap.
        """
        return self._level.read(self.master)

    def record(self, path):
        if self._tap is None:
            raise RuntimeError("recording needs an audio pump with a tap")
        self._open_tap(RECORD_FRAMES)
        self._recorder = Recorder(path)

    def stop_recording(self):
        if self._recorder is None:
            return None
        self._hear()
        r, self._recorder = self._recorder, None
        self._open_tap(METER_FRAMES)
        return r.close()

    def close(self):
        self.stop_recording()
        if self._tap is not None:
            self._tap = None
            pump.tap(None)
        self.stop()
        self.output.close()
        if self.input is not None and hasattr(self.input, "close"):
            self.input.close()
        # The master voice lets go of the chain before the effects go.
        self._out.voice[0].stop()
        for p in self.pedals:
            p.release()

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


class Recorder:
    """Writes what the pump plays, from the audio the engine reads off its tap."""

    def __init__(self, path):
        self.path = path
        self._chunks = []
        self.lost = 0

    def take(self, samples, lost=0):
        """Keep a stretch of samples; *lost* bytes before it were overwritten."""
        self._chunks.append(bytes(samples))
        self.lost += lost

    def close(self):
        from . import wavfile

        pcm = b"".join(self._chunks)
        wavfile.write(self.path, SAMPLE_RATE, CHANNELS, pcm)
        return len(pcm) // (2 * CHANNELS)
