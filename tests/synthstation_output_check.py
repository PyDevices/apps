# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Synth Station's cost and underrun readings on a board that plays through ``audio_out``.

    python tests/synthstation_output_check.py
    micropython tests/synthstation_output_check.py

Runs on CPython and on unix MicroPython with ``apps/`` on the path, and needs
neither LVGL nor audiodsp. A stand-in ``board_peripherals`` has no I2S wire
of its own, so `Output` plays through its ``audio_out``, which reports
``pumped``; a stand-in pump reports the counters a speaker would see.
Prints ``RESULT OK``, or ``FAIL`` lines and exit status 1.
"""

import sys

FRAME_BYTES = 4  # 16-bit stereo
BLOCK_FRAMES = 256  # audio_out's block, not the 128 Synth Station gives its own I2S

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL", what)


class Pump:
    """A pump with byte totals and no separate count of silence."""

    def __init__(self):
        self.counts = dict(blocks=0, bytes=0, busy_us=0, slowest_us=0,
                           sink_bytes=0, dma_bytes=0, dropped=0, starved_available=False)

    def available(self, feature):
        # A sample can exist even when the player cannot attach it.
        return feature == "Tap"

    def health(self):
        return self.counts

    def run(self, blocks, pull_us_each, clocked_out=None):
        """*blocks* more blocks, each *pull_us_each* to render.

        The DMA clocks out *clocked_out* bytes meanwhile: by default what the
        pump wrote, so the speaker never runs dry.
        """
        w = self.counts
        nbytes = blocks * BLOCK_FRAMES * FRAME_BYTES
        w["blocks"] += blocks
        w["bytes"] += nbytes
        w["busy_us"] += blocks * pull_us_each
        w["sink_bytes"] += nbytes
        w["dma_bytes"] += nbytes if clocked_out is None else clocked_out


PUMP = Pump()


class AudioFormat:
    def __init__(self, rate, channels, bits):
        self.rate = rate


class audiodev:
    AudioFormat = AudioFormat
    pump = PUMP


class Out:
    pumped = True

    def attach(self, scope):
        pass

    def play(self, sample):
        pass

    def stop(self):
        pass

    def detach(self):
        pass

    def close(self):
        pass


class Peripherals:
    """A board with a speaker behind ``audio_out`` and no ``AUDIO_OUT`` wire."""

    AUDIO_OUT = None

    @staticmethod
    def audio_out(fmt, **kwargs):
        return Out()


class Instrument:
    output = object()


sys.modules["board_peripherals"] = Peripherals
sys.modules["audiodev"] = audiodev
sys.modules["audiodev.pump"] = PUMP

from synthstation.audio import Output  # noqa: E402

out = Output(None)
check(not out.on_board, "a board with no I2S wire plays through audio_out")
out.start(Instrument())

# ---- the voice cap's two readings ---------------------------------------------

check(out.pull_us() is None, "pull_us is None before a block has landed")
PUMP.run(8, 3000)
cost = out.pull_us()
check(cost == 3000, "pull_us reads the blocks' mean render time through audio_out: %r" % (cost,))
check(out.block_us() == BLOCK_FRAMES * 1000000 // 48000,
      "block_us is audio_out's block, not the app's own I2S block: %r" % (out.block_us(),))
check(out.pull_us() is None, "pull_us is None when no block has landed since the last read")

# ---- the underrun count ---------------------------------------------------------

block = BLOCK_FRAMES * FRAME_BYTES
PUMP.run(0, 0, clocked_out=2 * block)  # the ring clocks silence before the first block lands
out.load()
check(out.underruns == 0, "the silence before the first block isn't an underrun: %d" % out.underruns)
PUMP.run(20, 2000, clocked_out=20 * block)
out.load()
check(out.underruns == 0, "a pump that keeps up counts no underrun: %d" % out.underruns)
PUMP.run(10, 6500, clocked_out=14 * block)  # the DMA ran 4 blocks of silence
out.load()
check(out.underruns == 1, "the DMA outrunning the pump counts an underrun: %d" % out.underruns)
check(PUMP.health()["dropped"] == 0, "the owner's dropped count stays 0 (what the readout used to show)")
check(out.starved_ms() == 4 * BLOCK_FRAMES * 1000 // 48000, "the silence heard is the gap: %d ms" % out.starved_ms())
PUMP.run(10, 6500, clocked_out=12 * block)
out.load()
check(out.underruns == 2, "a second gap counts again: %d" % out.underruns)
PUMP.run(10, 2000, clocked_out=10 * block)
out.load()
check(out.underruns == 2, "no new gap, no new count: %d" % out.underruns)

# ---- a computer's pump has no I2S -----------------------------------------------

out.stop()
PUMP.__init__()
out.start(Instrument())
PUMP.run(10, 1000, clocked_out=0)
out.load()
PUMP.counts["dropped"] = 3
PUMP.run(10, 1000, clocked_out=0)
out.load()
check(out.underruns == 3, "with no I2S count, underruns are the owner's dropped blocks: %d" % out.underruns)

PUMP.counts["skipped_frames"] = 1760
out.load()
out.load()
check(out.underruns == 4, "one interval with skipped frames counts once")
PUMP.counts["skipped_frames"] += 1
PUMP.counts["dropped"] += 2
out.load()
check(out.underruns == 7, "new skips and dropped blocks both count")
out.stop()
PUMP.__init__()
out.start(Instrument())
PUMP.counts["skipped_frames"] = 1
out.load()
check(out.underruns == 1, "a new instrument starts a fresh count")

if failures:
    print("RESULT FAIL", len(failures))
    sys.exit(1)
print("RESULT OK")
