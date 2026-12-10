# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What the header's meter, MIDI light and load readout show, and where it
comes from.

Adapted from Synth Station's ``audio.py`` and ``meters.py`` (PyDevices/apps,
MIT; see NOTICE): how it reads the level from the pump's tap, how it works
out the render load and counts underruns from the pump's status, and how its
bar falls and its light fades. The drawing isn't here: the panel shows these
on applibs.ui.controls's controls.

Together the meter and the light say which side a silence is on: the light
with no meter is a note the engine didn't sound, and neither means nothing
arrived. The meter shows what goes to the audio out: after fmsynth's own
volume and limiter, and before the codec's or the computer's volume, which
doesn't move it.
"""

import math
import struct
import time
from array import array

#: The peaks an empty and a full meter stand for.
FLOOR_DB = -60.0
TOP_DB = 0.0
#: A meter's steps, 3 dB each. Every redraw of the panel slows the pump a
#: little, so the meter draws ten times a second and a held note stays still
#: within a step.
BAR_TOP = 20
TICK_MS = 100
#: How often the load and the underruns are read, in milliseconds.
STATUS_MS = 500
#: The shortest stretch a load is measured over, in microseconds.
MEASURE_US = 200000
#: Taken off per tick: the meter falls in a second, and the light goes out in
#: 200 ms, so that hits at 120 bpm stay apart.
BAR_DECAY = 2
LIGHT_DECAY = 64
#: The softest note's flash, of 127, so that it can still be seen.
LIGHT_FLOOR = 64

#: What `Monitor.levels` looks at: the newest 100 ms, every 40th frame, which
#: is enough for a meter and costs the app about a millisecond.
LEVEL_FRAMES = 4800
LEVEL_STEP = 40
TAP_FRAMES = 8192

# Where the pump's status block keeps what `Monitor.load` reads.
_BLOCKS, _BYTES, _PULL_US, _SINK_BYTES, _MAX_PULL_US, _DMA_BYTES = 0, 1, 12, 15, 20, 21


if hasattr(time, "ticks_us"):
    _now_us = time.ticks_us
    _us_since = time.ticks_diff
else:

    def _now_us():
        return time.perf_counter_ns() // 1000

    def _us_since(end, start):
        return end - start


def bar_height(peak):
    """A peak in 0.0 to 1.0 as a meter's height in 0 to `BAR_TOP`."""
    if peak <= 0:
        return 0
    db = 20 * math.log10(peak)
    return max(0, min(BAR_TOP, int((db - FLOOR_DB) * BAR_TOP / (TOP_DB - FLOOR_DB))))


def status_text(load, underruns):
    """The readout: render load as a percentage, and the underruns counted."""
    return "LOAD --" if load is None else "LOAD %d%% U%d" % (load, underruns)


class Bar:
    """A meter's height from the newest peak: it jumps up and falls slowly."""

    def __init__(self):
        self.shown = 0

    def tick(self, peak):
        """Take *peak*, 0.0 to 1.0; return the height to show, 0 to `BAR_TOP`."""
        shown = self.shown
        height = bar_height(peak)
        if height < shown:
            # A step's wobble isn't worth a redraw, but silence is empty.
            if height == shown - 1 and height:
                height = shown
            else:
                height = max(height, shown - BAR_DECAY)
        self.shown = height
        return height


class Light:
    """The MIDI light: a note strikes it, and it fades over two ticks."""

    def __init__(self):
        self.level = 0

    def strike(self, velocity):
        """A note came in."""
        self.level = max(self.level, LIGHT_FLOOR + velocity * (127 - LIGHT_FLOOR) // 127)

    def tick(self):
        """Return how bright it is now, 0 to 127, and fade it a step."""
        level = self.level
        self.level = max(0, level - LIGHT_DECAY)
        return level


class Monitor:
    """Watches what an ``audio_out`` plays: its level, load and underruns.

    ``attach(out)`` after ``out.play()``, ``detach()`` before it closes.
    Everything reads as silence and "not measured" where the audio doesn't
    go through the pump, or the pump has no tap.
    """

    def __init__(self, rate, channels):
        self.rate = rate
        self.channels = channels
        self._out = None
        self._owner = None
        self._tap = None
        self._level_buf = None
        self._last = None
        self._starved = 0
        self.underruns = 0
        self.load_pct = None
        self.worst_pct = None
        try:
            import audiopump
        except ImportError:
            audiopump = None
        self._pump = audiopump
        #: The clock the load is measured against, in microseconds.
        self.clock = _now_us

    def attach(self, out):
        self._out = out
        self._owner = None
        self._last = None
        self._starved = 0
        self.underruns = 0
        self.load_pct = None
        self.worst_pct = None
        pump = self._pump
        if pump is None or not hasattr(pump, "Tap"):
            return
        if self._tap is None:
            self._tap = pump.Tap(frames=TAP_FRAMES, channel_count=self.channels)
            self._level_buf = array("h", bytes(LEVEL_FRAMES * self.channels * 2))
        pump.tap(self._tap)

    def detach(self):
        self._out = None
        self._owner = None
        if self._tap is not None:
            self._tap = None
            self._pump.tap(None)

    def levels(self):
        """The newest audio's left and right peaks, 0.0 to 1.0.

        Both 0.0 when nothing new has gone out, or where there's no tap.
        """
        if self._tap is None:
            return 0.0, 0.0
        buf = self._level_buf
        channels = self.channels
        samples = self._tap.readinto(buf) // 2
        left = right = 0
        for i in range(0, samples - channels + 1, LEVEL_STEP * channels):
            v = buf[i]
            if v < 0:
                v = -v
            if v > left:
                left = v
            v = buf[i + channels - 1]
            if v < 0:
                v = -v
            if v > right:
                right = v
        return left / 32768, right / 32768

    def _pump_owner(self):
        """audiodev's pump owner, once ``audio_out`` plays through the pump."""
        out = self._out
        if out is None or not getattr(out, "pumped", False):
            return None
        if self._owner is None:
            try:
                from audiodev import pump

                self._owner = pump.owner()
            except Exception:
                return None
        return self._owner

    def load(self):
        """Update ``load_pct``, ``worst_pct`` and ``underruns``; return them.

        ``load_pct`` is the render time of the blocks since the last call as
        a percentage of the time that passed: over 100 can't keep up.
        ``worst_pct`` is the slowest single block since `attach`, against
        the time a block had. Both are measured against the clock, not
        worked out from the bytes played: the pump counts bytes as the
        output takes them, and a board's I2S takes two channels for a synth
        that makes one. ``underruns`` counts the calls between which the
        speaker fell further behind than ever before, and more than a block
        behind (on a board), or blocks the output had no room for (on a
        desktop). Both loads are None until there's something to measure.
        """
        owner = self._pump_owner()
        if owner is None or self._pump is None:
            return self.load_pct, self.worst_pct, self.underruns
        try:
            status = owner.status()
        except Exception:
            status = None
        if status is None:
            return self.load_pct, self.worst_pct, self.underruns
        w = struct.unpack_from("<%dQ" % self._pump.STATUS_WORDS, status)
        blocks, nbytes, pull_us = w[_BLOCKS], w[_BYTES], w[_PULL_US]
        now = self.clock()
        last = self._last
        if last is None:
            self._last = (blocks, now, pull_us)
        elif _us_since(now, last[1]) >= MEASURE_US:
            # Over less time than this the count of blocks is too coarse to
            # say how long one lasts.
            self._last = (blocks, now, pull_us)
            if blocks > last[0]:
                elapsed = _us_since(now, last[1])
                self.load_pct = (pull_us - last[2]) * 100 // elapsed
                self.worst_pct = w[_MAX_PULL_US] * (blocks - last[0]) * 100 // elapsed
        # Through audio_out the pump counts what its own I2S clocked out; a
        # desktop's pump never touches I2S and leaves this at 0.
        dma = w[_DMA_BYTES] if self._pump.STATUS_WORDS > _DMA_BYTES else 0
        if dma:
            # On a board the DMA clocks out silence when the pump is late:
            # bytes it sent that the pump never wrote are a gap you heard.
            # It always runs up to a block ahead of the pump, which hands
            # over a block at a time, so less than a block is no gap.
            gap = dma - w[_SINK_BYTES]
            if gap > self._starved:
                self._starved = gap
                # The ring clocks silence before the first block lands:
                # that's the start, not a gap.
                if last is not None and blocks and gap > nbytes // blocks:
                    self.underruns += 1
        else:
            try:
                self.underruns = owner.health().get("dropped", 0)
            except Exception:
                pass
        return self.load_pct, self.worst_pct, self.underruns
