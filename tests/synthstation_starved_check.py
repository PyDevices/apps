# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Synth Station's starved count on a board that plays on its own I2S wire.

    python tests/synthstation_starved_check.py
    micropython tests/synthstation_starved_check.py

Runs on CPython and on unix MicroPython with ``apps/`` on the path. A
stand-in ``audiodev.pump`` reports the I2S driver's counts: it has the
byte total the DMA has clocked out and the driver's own count of bytes that
went out with no audio in them. A write to a board's flash holds off the
interrupt behind the first, so that total falls behind the clock while the
second keeps counting; `Output` must report the second. Prints ``RESULT
OK``, or ``FAIL`` lines and exit status 1.
"""

import sys

FRAME_BYTES = 4  # 16-bit stereo
BLOCK_FRAMES = 128

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL", what)


class Pump:
    def __init__(self):
        self.counts = dict(blocks=0, bytes=0, busy_us=0, slowest_us=0,
                           sink_bytes=0, dma_bytes=0, starved_available=True, starved=0)
        self.client = None

    def available(self, feature):
        return feature == "FixedI2SDriver"

    def FixedI2SDriver(self, wire, fmt, **kwargs):
        check(wire is AudioOut.wire and fmt == (48000, 2, 16), "the board's stereo I2S wire")
        check(kwargs == dict(dma_desc=4, dma_frame=128, timeout_ms=500),
              "the instrument keeps its 10.7 ms DMA ring and 500 ms timeout")
        return self

    def owner(self):
        return self

    def play(self, client, sample, driver, raises):
        check(driver is self and sample is Instrument.output, "the driver plays the instrument")
        self.client = client
        return True

    def stop(self, client):
        check(self.client is client, "stop releases this player")
        self.client = None

    def health(self):
        return self.counts

    def run(self, blocks, pull_us_each=1000):
        h = self.counts
        nbytes = blocks * BLOCK_FRAMES * FRAME_BYTES
        h["blocks"] += blocks
        h["bytes"] += nbytes
        h["busy_us"] += blocks * pull_us_each
        h["slowest_us"] = max(h["slowest_us"], pull_us_each)
        h["sink_bytes"] += nbytes
        return nbytes


class AudioDev:
    pump = Pump()

    @staticmethod
    def AudioFormat(rate, channels, bits):
        return rate, channels, bits


class Wire:
    port = 0
    sck = 1
    ws = 2
    sd = 3
    mck = None
    mck_fs = 256


class AudioOut:
    wire = Wire()


class Peripherals:
    """A board with its speaker on an I2S wire."""

    AUDIO_OUT = AudioOut()


class Instrument:
    output = object()


sys.modules["board_peripherals"] = Peripherals
sys.modules["audiodev"] = AudioDev
pump = AudioDev.pump
counts = pump.counts

from synthstation.audio import Output  # noqa: E402

out = Output(None)
check(out.on_board, "a board with an I2S wire plays on it")
out.start(Instrument())

out.pull_us()
counts["dma_bytes"] += pump.run(20)
out.load()
check(out.underruns == 0 and out.starved_ms() == 0,
      "a pump that keeps up starves nothing: %d underruns, %d ms" % (out.underruns, out.starved_ms()))

# This thread held up between reading the two totals: the DMA total is old,
# the pump's is new. Nothing went quiet, and the driver says so.
pump.run(40)
out.load()
check(out.underruns == 0 and out.starved_ms() == 0,
      "a pause between two reads is not silence: %d underruns, %d ms" % (out.underruns, out.starved_ms()))
counts["dma_bytes"] = counts["sink_bytes"]

# A flash write: 800 ms goes by, the pump writes nothing, the interrupt that
# counts the DMA's bytes is held off for all but 100 ms of it, and the
# driver's own count has the whole 800 ms.
ms = 48000 * FRAME_BYTES // 1000
counts["dma_bytes"] += 100 * ms
counts["starved"] += 800 * ms
out.load()
check(out.underruns == 1, "the write counts as one underrun: %d" % out.underruns)
check(out.starved_ms() == 800, "the silence is the driver's count, 800 ms: %d ms" % out.starved_ms())

counts["dma_bytes"] += pump.run(20)
out.load()
check(out.underruns == 1 and out.starved_ms() == 800,
      "no new silence, no new count: %d underruns, %d ms" % (out.underruns, out.starved_ms()))

check(out.pull_us() == 1000 and out.block_us() == 2666, "the voice cap uses 128-frame blocks")
check(out.load_pct == 37 and out.worst_pct == 37, "load comes from the public counters")
out.close()
check(pump.client is None, "closing releases the instrument")

if failures:
    print("RESULT FAIL (%d)" % len(failures))
    sys.exit(1)
print("RESULT OK")
