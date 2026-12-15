# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The sound out, and what rendering it costs.

On a board whose ``board_peripherals`` publishes ``AUDIO_OUT`` with an I2S
wire, and whose firmware has the audio pump's I2S driver, the instrument's
output goes to the pump, which pulls it on its own core and writes each
block straight into I2S. The codec is powered through the board's
``audio_power`` when it has one. Anywhere else (a desktop) it plays through
the board config's ``audio_out``, which uses the pump too where there is
one. On a computer that's the sound device chosen for ``audio.out`` (the
connections picker, or `endpointkit.select`), and the instrument moves
there while it plays when the choice changes.

`Output.load` reads the pump's health counters to show how long a block of
audio took to render, as a share of how long it lasts, and how many times
the speaker ran dry since the instrument started. Where ``audio_out`` plays
through the pump, the same counters drive the readout and the voice cap.
"""

import sys
from array import array

RATE = 48000
CHANNELS = 2
#: Codec volume, 0 to 100, on a board that has one.
VOLUME = 85
#: The I2S DMA ring, in descriptors of so many frames. 4 x 128 is 10.7 ms
#: of latency at 48 kHz: short enough to play, long enough to ride out a
#: screen redraw.
DMA_DESC = 4
DMA_FRAME = 128

#: A browser's queue, in 10 ms chunks, and how far a stall may catch up, which
#: has to clear the queue or the first stall cuts the queue back to it. 40 ms
#: plays well on a keyboard; 120 ms rode out more but was too slow to play.
BROWSER_LOOKAHEAD = 4
BROWSER_CATCHUP = 6

#: What :meth:`Output.levels` looks at: the newest 100 ms, every 40th frame, which
#: is enough for a meter and costs the app about a millisecond.
LEVEL_FRAMES = 4800
LEVEL_STEP = 40
#: The pump's tap holds this much, more than the app reads between two looks.
TAP_FRAMES = 8192

class Output:
    """Plays one instrument at a time.

    *scope* is the app's scope: the desktop output runs its service on the
    app's timers. Construct it once; `start` and `stop` swap
    instruments; `close` powers the codec down.
    """

    def __init__(self, scope, rate=RATE, channels=CHANNELS):
        self.scope = scope
        self.rate = rate
        self.channels = channels
        self.instrument = None
        self._out = None
        self._powered = False
        self._playing = False
        #: The codec volume asked for since opening, or None for the default.
        self.volume = None
        self._wire = None
        self._power = None
        self._starved = 0
        self._base = 0
        self._last = None
        self._driver_last = None
        self._gov = None
        self._block_us = None
        self._tap = None
        self._level_buf = None
        self.underruns = 0
        self.load_pct = None
        self.worst_pct = None
        import board_peripherals as bp
        from audiodev import pump

        self._bp = bp
        self._pump = pump
        wire = getattr(getattr(bp, "AUDIO_OUT", None), "wire", None)
        if getattr(wire, "sck", None) is not None and pump.available("FixedI2SDriver"):
            self._wire = wire
            self._power = getattr(bp, "audio_power", None)
        #: The computer's sound device chosen for ``audio.out``, or None for its default.
        self.device = None
        follow = getattr(scope, "follow", None)
        if follow is not None and self._wire is None:
            from applibs.app import connections

            self._device_of = connections.device
            self.device = connections.device(follow("audio.out", self._moved))

    def _moved(self, endpoints):
        """Another sound output was chosen: the instrument plays on there."""
        self.device = self._device_of(endpoints)
        if self.instrument is not None and self._out is not None:
            self.start(self.instrument)

    @property
    def on_board(self):
        """True when this drives the board's I2S itself."""
        return self._wire is not None

    @property
    def can_play(self):
        """True when there's somewhere to play: the board's own I2S, or the
        board config's ``audio_out``."""
        return self._wire is not None or getattr(self._bp, "audio_out", None) is not None

    def start(self, inst):
        """Play *inst*'s output, replacing whatever was playing."""
        from audiodev import AudioFormat

        self.stop()
        self.underruns = 0
        self._starved = 0
        self._base = 0
        self._last = None
        self._driver_last = None
        self._gov = None
        self._block_us = None
        self.load_pct = None
        self.worst_pct = None
        if self._wire is not None:
            if self._power is not None and not self._powered:
                self._power(True, volume=VOLUME if self.volume is None else self.volume)
                self._powered = True
            driver = self._pump.FixedI2SDriver(
                self._wire, AudioFormat(self.rate, self.channels, 16),
                dma_desc=DMA_DESC, dma_frame=DMA_FRAME, timeout_ms=500)
            owner = self._pump.owner()
            if not owner.play(self, inst.output, driver=driver, raises=True):
                raise RuntimeError(owner.fault())
            self._playing = True
            self._driver_last = 0
        else:
            # A computer's default output buffers for playback, too long for keys.
            kwargs = {}
            if sys.platform == "webassembly":
                kwargs = {"lookahead_chunks": BROWSER_LOOKAHEAD, "max_catchup_chunks": BROWSER_CATCHUP}
            if self.device is not None:
                kwargs["device"] = self.device
            out = self._bp.audio_out(AudioFormat(self.rate, self.channels, 16), latency="low", **kwargs)
            out.attach(self.scope)  # its service() on the app's timer
            if self.volume is not None:
                out.set_volume(self.volume)
            out.play(inst.output)
            self._out = out
        self._attach_tap()
        self.instrument = inst

    def stop(self):
        """Silence. The instrument is left as it is, not deinitialised."""
        self.instrument = None
        if self._tap is not None:
            self._pump.tap(None)
        if self._wire is not None:
            if self._playing:
                self._pump.owner().stop(self)
                self._playing = False
            return
        out = self._out
        self._out = None
        if out is not None:
            out.stop()
            out.detach()
            out.close()

    def _attach_tap(self):
        pump = self._pump
        if not (pump.available("Tap") and pump.available("tap")):
            return
        if self._tap is None:
            self._tap = pump.Tap(frames=TAP_FRAMES, channel_count=self.channels)
            self._level_buf = array("h", bytes(LEVEL_FRAMES * self.channels * 2))
        pump.tap(self._tap)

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

    def set_volume(self, percent):
        """The codec's volume, 0 to 100, now and for the next instrument."""
        self.volume = percent
        if self._powered:
            self._power(True, volume=percent)
        elif self._out is not None:
            self._out.set_volume(percent)

    def close(self):
        self.stop()
        if self._powered:
            self._powered = False
            try:
                self._power(False)
            except Exception:
                pass

    def _health(self):
        if self._playing or getattr(self._out, "pumped", False):
            return self._pump.health()
        return None

    def load(self):
        """Update ``load_pct``, ``worst_pct`` and ``underruns``; return them.

        ``load_pct`` is the render time of the blocks since the last call as
        a percentage of the time they last: over 100 can't keep up.
        ``worst_pct`` is the slowest single block since `start`.
        ``underruns`` counts the calls between which the speaker ran out of
        audio (on a board), or blocks the output had no room for (on a
        desktop). Both loads are None until there's something to measure.
        """
        health = self._health()
        if health is None:
            return self.load_pct, self.worst_pct, self.underruns
        blocks, nbytes, pull_us = health["blocks"], health["bytes"], health["busy_us"]
        last = self._last
        self._last = (blocks, nbytes, pull_us)
        if last is not None and blocks > last[0]:
            frames = (nbytes - last[1]) // (self.channels * 2)
            if frames > 0:
                self.load_pct = (pull_us - last[2]) * self.rate // (frames * 10000)
            block_frames = frames // (blocks - last[0])
            if block_frames:
                self.worst_pct = health["slowest_us"] * self.rate // (block_frames * 10000)
        dma = health["dma_bytes"]
        if health.get("starved_available"):
            # The interrupt counts silence even when a flash write delays
            # the DMA total. The two byte totals can also swing by a block
            # between reads while the speaker is playing normally.
            starved = health["starved"]
            prev = self._driver_last
            self._driver_last = starved
            if prev is not None:
                # The count starts again from 0 when the channel reopens.
                rise = starved - prev if starved >= prev else starved
                if rise:
                    self._starved += rise
                    self.underruns += 1
            return self.load_pct, self.worst_pct, self.underruns
        if dma:
            # On a board the DMA clocks out silence when the pump is late:
            # bytes it sent that the pump never wrote are a gap you heard.
            gap = dma - health["sink_bytes"]
            if gap > self._starved:
                self._starved = gap
                # The ring clocks silence before the first block lands:
                # that's the start, not a gap.
                if last is not None:
                    self.underruns += 1
                else:
                    self._base = gap
        else:
            self.underruns = health["dropped"]
        return self.load_pct, self.worst_pct, self.underruns

    def pull_us(self):
        """Mean render time of a block since the last call, in microseconds.

        None when nothing plays through the pump, or no block has landed
        since the last call. The pump renders on its own core, so this is
        what the instrument costs, whoever is late.
        """
        health = self._health()
        if health is None:
            return None
        total, busy, nbytes = health["blocks"], health["busy_us"], health["bytes"]
        last = self._gov
        self._gov = (total, busy, nbytes)
        if last is None or total <= last[0]:
            return None
        blocks = total - last[0]
        frames = (nbytes - last[2]) // (self.channels * 2 * blocks)
        if frames > 0 and not self.on_board:
            # audio_out chose the block; on our own I2S it's DMA_FRAME.
            self._block_us = frames * 1000000 // self.rate
        return (busy - last[1]) // blocks

    def block_us(self):
        """How long one block of the pump lasts, in microseconds.

        Measured from the blocks `pull_us` last read; until then, the block
        this drives I2S with itself.
        """
        if self._block_us is not None:
            return self._block_us
        return DMA_FRAME * 1000000 // self.rate

    def starved_ms(self):
        """On a board, the silence heard since `start`, in ms."""
        return (self._starved - self._base) * 1000 // (self.rate * self.channels * 2)
