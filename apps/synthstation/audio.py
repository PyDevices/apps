# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The sound out, and what rendering it costs.

Choose Audio Out in Connections to move the instrument while it plays.
For the board's own codec the pump writes straight to I2S with a short
DMA ring. Other outputs use the selected transport's audiodev player.

`Output.load` reads the pump's health counters to show how long a block of
audio took to render, as a share of how long it lasts, and how many times
the speaker ran dry since the instrument started. Where ``audio_out`` plays
through the pump, the same counters drive the readout and the voice cap.
"""

import sys
from array import array

try:
    import endpointkit
except ImportError:
    endpointkit = None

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
    instruments; `close` powers the codec down. *on_move* lets the station
    restart playback when the selected output changes; without it, the
    instrument playing moves to the new output by itself.
    """

    def __init__(self, scope, rate=RATE, channels=CHANNELS, on_move=None):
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
        self._skipped_frames = 0
        self._skip_intervals = 0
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
        self._on_move = on_move
        follow = getattr(scope, "follow", None)
        if follow:
            self._endpoints = follow("audio.out", self._moved)
        else:
            self._endpoints = endpointkit.selected("audio.out") if endpointkit else []

    def _moved(self, endpoints):
        self._endpoints = endpoints
        if self._on_move is not None:
            self._on_move()
        elif self.instrument is not None:
            self.start(self.instrument)

    @property
    def on_board(self):
        """True when this drives the board's I2S itself."""
        return self._wire is not None and (
            not self._endpoints or self._endpoints[0].id == "board-out:main")

    @property
    def can_play(self):
        """True when there's somewhere to play: the board's own I2S, or the
        board config's ``audio_out``."""
        return self._wire is not None or getattr(self._bp, "audio_out", None) is not None

    def start(self, inst):
        """Play *inst*'s output, replacing whatever was playing."""
        from audiodev import AudioFormat

        self.stop()
        self._skipped_frames = 0
        self._skip_intervals = 0
        self.underruns = 0
        self._starved = 0
        self._base = 0
        self._last = None
        self._driver_last = None
        self._gov = None
        self._block_us = None
        self.load_pct = None
        self.worst_pct = None
        ep = self._endpoints[0] if self._endpoints else None
        try:
            if not self.on_board:
                self._power_down()
            # follow() omits missing devices, even the first choice.
            if endpointkit is not None:
                ids = endpointkit.selection("audio.out")
                if ids and (ep is None or ids[0] != ep.id):
                    raise OSError("%s is unavailable" % ids[0])
            if ep is not None and ep.error:
                raise OSError(ep.error)
            self._play(inst, ep, AudioFormat(self.rate, self.channels, 16))
        except Exception as exc:
            self.close()
            name = ep.label if ep is not None else "Audio Out"
            raise RuntimeError("Cannot play through %s: %s" % (name, exc))
        self._attach_tap()
        self.instrument = inst

    def _play(self, inst, ep, fmt):
        if self.on_board:
            if self._power is not None and not self._powered:
                self._power(True, volume=VOLUME if self.volume is None else self.volume)
                self._powered = True
            driver = self._pump.FixedI2SDriver(
                self._wire, fmt,
                dma_desc=DMA_DESC, dma_frame=DMA_FRAME, timeout_ms=500)
            owner = self._pump.owner()
            if not owner.play(self, inst.output, driver=driver, raises=True):
                raise RuntimeError(owner.fault())
            self._playing = True
            self._driver_last = 0
            return

        if ep is not None and hasattr(ep.provider, "open_out"):
            from applibs.app import volume

            # The board's routed factory would use its own speaker while
            # a chosen Bluetooth speaker is still connecting.
            if ep.state != endpointkit.CONNECTED:
                raise OSError("not connected")
            out = volume.track(ep.provider.open_out(ep, fmt, latency="low"))
        else:
            kwargs = {}
            if sys.platform == "webassembly":
                kwargs = {"lookahead_chunks": BROWSER_LOOKAHEAD, "max_catchup_chunks": BROWSER_CATCHUP}
            if ep is not None:
                if "device" not in ep.caps and "page_device" not in ep.caps:
                    raise OSError("no audio player for this connection")
                if ep.caps.get("device") is not None:
                    kwargs["device"] = ep.caps["device"]
            out = self._bp.audio_out(fmt, latency="low", **kwargs)
        self._out = out
        out.attach(self.scope)
        if self.volume is not None:
            out.set_volume(self.volume)
        out.play(inst.output)

    def stop(self):
        """Silence. The instrument is left as it is, not deinitialised."""
        self.instrument = None
        if self._tap is not None:
            self._pump.tap(None)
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
        self._power_down()

    def _power_down(self):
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
        audio on a board. On a desktop it counts dropped blocks plus one
        for each interval in which the player skipped frames to catch up.
        Both loads are None until there's something to measure.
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
            skipped = health.get("skipped_frames", 0)
            if skipped > self._skipped_frames:
                self._skip_intervals += 1
            self._skipped_frames = skipped
            self.underruns = health["dropped"] + self._skip_intervals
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
