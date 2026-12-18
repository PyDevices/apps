# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Output adapters. The output's clock drives the engine: it pulls the graph.

DefaultOutput is the board's `audio_out` role, or a computer's default device
through audiodev's player. WasapiOutput is a Windows speaker the pump writes
itself, with no Python in the path: the low-latency one, and the one a live
input wants.
"""

from . import CHANNELS, SAMPLE_RATE
from .inputs import in_browser

#: Chunks of 40 ms the browser's player keeps scheduled ahead.
BROWSER_LOOKAHEAD = 5

VOLUME = 80  # the codec's, where the board has one: on an ES8311, -10 dB


class DefaultOutput:
    kind = "default"

    def __init__(self, latency=None, device=None):
        from audiodev import AudioFormat, auto

        fmt = AudioFormat(SAMPLE_RATE, CHANNELS, 16)
        # A computer names the device the picker chose; a board's audio_out
        # follows that choice itself and takes no such argument.
        kwargs = {} if device is None else {"device": device}
        if in_browser():
            # A page's output runs late whenever the computer is busy, and
            # two chunks ahead ran dry under load where five held.
            kwargs["lookahead_chunks"] = BROWSER_LOOKAHEAD
        try:
            import board_peripherals as bp

            self.player = bp.audio_out(fmt, latency=latency, **kwargs)
        except (ImportError, AttributeError):
            self.player = auto.audio_out(fmt, latency=latency, **kwargs)
        if hasattr(self.player, "set_volume"):
            self.player.set_volume(VOLUME)
        self.sample_rate = SAMPLE_RATE
        self.channel_count = CHANNELS
        self.clock = "device"

    def play(self, sample):
        self.player.play(sample)

    def stop(self):
        self.player.stop()

    def service(self):
        self.player.service()

    def describe(self):
        t = getattr(self.player, "transport", None)
        return "%s, %d Hz" % (type(t).__name__, self.sample_rate)

    def close(self):
        try:
            self.player.stop()
        finally:
            self.player.close()


class WasapiOutput:
    """A Windows speaker written by the pump's own thread (audioif's
    "wasapi" sink). `device` is an endpoint ID, or None for the default.

    `prime_ms` is the silence queued ahead of the first block and
    `buffer_ms` the device buffer asked for: together they set how much the
    speaker holds once the pump is ahead of it."""

    kind = "wasapi"

    def __init__(self, device=None, prime_ms=10, buffer_ms=20):
        try:
            from audioutility import I2SOut
        except ImportError:
            from audiobusio import I2SOut

        sink = "wasapi:%d:%d:%d:%d" % (SAMPLE_RATE, CHANNELS, prime_ms,
                                       buffer_ms)
        if device:
            sink += "@" + device
        self.out = I2SOut(0, 1, 2, sample_rate=SAMPLE_RATE, sink=sink)
        self.device = device
        self.sample_rate = SAMPLE_RATE
        self.channel_count = CHANNELS
        self.clock = "device"
        self.name = device or "default output"
        try:
            import _audioif

            self.name = _audioif.endpoint(device, False)[1]
        except (AttributeError, OSError):
            pass

    @staticmethod
    def available():
        try:
            import _audioif
        except ImportError:
            return False
        return hasattr(_audioif, "sink_stats")

    def play(self, sample):
        self.out.play(sample, loop=False)

    def stop(self):
        self.out.stop()

    def service(self):
        pass

    def stats(self):
        import _audioif

        return _audioif.sink_stats()

    def held_frames(self):
        """Frames queued in the speaker at the pump's last write."""
        st = self.stats()
        return st[6] if st else 0

    def period_frames(self):
        """The Windows engine's period for the speaker, 0 until it opens."""
        st = self.stats()
        return st[8] if st and len(st) > 8 else 0

    def describe(self):
        return "%s, WASAPI on the pump" % self.name

    def close(self):
        self.out.deinit()
