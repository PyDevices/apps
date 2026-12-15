# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The meter's fall, the MIDI light, and the level, load and underruns read
off a pump, with no display and no audio out.

Run with `python -m unittest tests.test_meters` from the folder root, or on
MicroPython with its `unittest` on the path: `micropython tests/test_meters.py`.
"""

import sys
import unittest

# No os.path, so that this also runs on MicroPython.
HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)

from fmsynth import meters  # noqa: E402
from fmsynth.engine import Engine  # noqa: E402


class FakeTap:
    """Hands over the samples it was given, once."""

    def __init__(self, frames=0, channel_count=1):
        self.samples = []

    def readinto(self, buf):
        samples, self.samples = self.samples, []
        for i, value in enumerate(samples):
            buf[i] = value
        return len(samples) * 2


class FakePump:
    Tap = FakeTap

    def __init__(self):
        self.tapped = None
        self.counts = dict(blocks=0, bytes=0, busy_us=0, slowest_us=0, dma_bytes=0,
                           sink_bytes=0, dropped=0)

    def available(self, feature):
        return feature in ("Tap", "tap")

    def tap(self, tap):
        self.tapped = tap

    def health(self):
        return self.counts

    def played(self, blocks, frames, pull_us, worst_us=0, dma=0, sink=0):
        w = self.counts
        w["blocks"] += blocks
        w["bytes"] += frames * 2
        w["busy_us"] += pull_us
        w["slowest_us"] = max(w["slowest_us"], worst_us)
        w["dma_bytes"] += dma
        w["sink_bytes"] += sink


class FakeOut:
    pumped = True


def monitor():
    m = meters.Monitor(48000, 1)
    m.now = 0
    m.clock = lambda: m.now
    m._pump = FakePump()
    m._tap = None
    m.attach(FakeOut())
    return m


class BarTest(unittest.TestCase):
    def test_a_peak_becomes_a_height_in_3_db_steps(self):
        self.assertEqual(meters.bar_height(0), 0)
        self.assertEqual(meters.bar_height(1.0), meters.BAR_TOP)
        self.assertEqual(meters.bar_height(0.5), 17)  # -6 dB
        self.assertEqual(meters.bar_height(0.001), 0)  # -60 dB
        self.assertEqual(meters.bar_height(2.0), meters.BAR_TOP)

    def test_it_jumps_up_and_falls_slowly(self):
        bar = meters.Bar()
        self.assertEqual(bar.tick(1.0), 20)
        self.assertEqual([bar.tick(0.0) for _ in range(4)], [18, 16, 14, 12])
        self.assertEqual(bar.tick(1.0), 20)
        for _ in range(10):
            bar.tick(0.0)
        self.assertEqual(bar.shown, 0)

    def test_one_step_of_wobble_is_not_redrawn(self):
        bar = meters.Bar()
        bar.tick(0.5)
        self.assertEqual(bar.tick(0.4), 17)  # -8 dB is one step down


class LightTest(unittest.TestCase):
    def test_a_note_lights_it_for_two_ticks(self):
        light = meters.Light()
        self.assertEqual(light.tick(), 0)
        light.strike(127)
        self.assertEqual([light.tick() for _ in range(3)], [127, 63, 0])

    def test_the_softest_note_still_shows(self):
        light = meters.Light()
        light.strike(1)
        self.assertTrue(light.tick() >= meters.LIGHT_FLOOR)
        self.assertEqual(light.tick(), 0)


class MonitorTest(unittest.TestCase):
    def test_the_level_is_the_newest_peak(self):
        m = monitor()
        self.assertEqual(m.levels(), (0.0, 0.0))
        m._tap.samples = [0] * 80 + [-16384] + [0] * 80
        self.assertEqual(m.levels(), (0.5, 0.5))
        self.assertEqual(m.levels(), (0.0, 0.0))

    def test_the_load_is_render_time_over_play_time(self):
        m = monitor()
        self.assertEqual(m.load(), (None, None, 0))
        self.assertEqual(meters.status_text(None, 0), "LOAD --")
        # 100 blocks of 256 frames last 533 ms; rendering them took 64 ms.
        m._pump.played(100, 25600, 64000, worst_us=1600)
        m.now += 533333
        load, worst, underruns = m.load()
        self.assertEqual((load, worst, underruns), (12, 30, 0))
        self.assertEqual(meters.status_text(load, underruns), "LOAD 12% U0")

    def test_the_load_doesnt_depend_on_how_many_channels_the_output_takes(self):
        # A board's I2S takes two channels for a synth that makes one: the
        # pump then counts twice the bytes for the same time.
        m = monitor()
        m.load()
        m._pump.played(100, 51200, 64000, worst_us=1600)
        m.now += 533333
        self.assertEqual(m.load()[:2], (12, 30))

    def test_a_second_look_too_soon_keeps_the_last_measure(self):
        m = monitor()
        m.load()
        m._pump.played(100, 25600, 64000, worst_us=1600)
        m.now += 533333
        self.assertEqual(m.load()[:2], (12, 30))
        # Two blocks in 5 ms would read as 60%: too few to say.
        m._pump.played(2, 512, 3000)
        m.now += 5000
        self.assertEqual(m.load()[:2], (12, 30))
        m._pump.played(98, 25088, 61000)
        m.now += 528333
        self.assertEqual(m.load()[:2], (12, 30))

    def test_a_desktop_counts_what_the_output_dropped(self):
        m = monitor()
        m.load()
        m._pump.played(10, 2560, 1000)
        m._pump.counts["dropped"] = 3
        self.assertEqual(m.load()[2], 3)

    def test_a_desktop_counts_each_interval_with_skipped_frames_once(self):
        m = monitor()
        m.load()
        m._pump.counts["skipped_frames"] = 1760
        self.assertEqual(m.load()[2], 1)
        self.assertEqual(m.load()[2], 1)
        m._pump.counts["skipped_frames"] += 1
        m._pump.counts["dropped"] = 3
        self.assertEqual(m.load()[2], 5)

    def test_a_board_counts_the_times_the_speaker_ran_dry(self):
        m = monitor()
        # The ring clocks silence before the first block: not an underrun.
        m._pump.played(1, 256, 100, dma=1024, sink=512)
        self.assertEqual(m.load()[2], 0)
        m._pump.played(10, 2560, 1000, dma=5120, sink=5120)
        self.assertEqual(m.load()[2], 0)
        m._pump.played(10, 2560, 1000, dma=6144, sink=5120)
        self.assertEqual(m.load()[2], 1)
        m._pump.played(10, 2560, 1000, dma=5120, sink=5120)
        self.assertEqual(m.load()[2], 1)

    def test_less_than_a_block_behind_is_not_an_underrun(self):
        # The DMA runs up to a block ahead of a pump that hands over a block
        # at a time: 512 bytes here.
        m = monitor()
        m._pump.played(1, 256, 100, dma=512, sink=512)
        m.load()
        m._pump.played(10, 2560, 1000, dma=5120 + 300, sink=5120)
        self.assertEqual(m.load()[2], 0)
        m._pump.played(10, 2560, 1000, dma=5120 + 200, sink=5120)
        self.assertEqual(m.load()[2], 0)
        m._pump.played(10, 2560, 1000, dma=5120 + 100, sink=5120)
        self.assertEqual(m.load()[2], 1)

    def test_nothing_is_measured_off_the_pump(self):
        m = monitor()
        m._out.pumped = False
        self.assertEqual(m.load(), (None, None, 0))

    def test_a_tap_without_a_player_stays_detached(self):
        m = meters.Monitor(48000, 1)
        m._pump = FakePump()
        m._pump.available = lambda feature: feature == "Tap"
        m.attach(FakeOut())
        self.assertEqual(m.levels(), (0.0, 0.0))
        self.assertTrue(m._pump.tapped is None)
        m.detach()

    def test_detach_lets_the_tap_go(self):
        m = monitor()
        pump = m._pump
        self.assertTrue(pump.tapped is not None)
        m.detach()
        self.assertTrue(pump.tapped is None)
        self.assertEqual(m.levels(), (0.0, 0.0))


class EngineTest(unittest.TestCase):
    def test_an_engine_with_no_audio_out_reads_as_silence(self):
        engine = Engine()
        self.assertEqual(engine.level(), 0.0)
        self.assertEqual(engine.load(), (None, None, 0))

    def test_the_engine_reads_its_monitor(self):
        engine = Engine()
        engine.monitor = monitor()
        engine.monitor._tap.samples = [8192]
        self.assertEqual(engine.level(), 0.25)
        engine.monitor._pump.played(100, 25600, 64000)
        engine.load()
        engine.monitor._pump.played(100, 25600, 128000)
        engine.monitor.now += 533333
        self.assertEqual(engine.load()[0], 24)


if __name__ == "__main__":
    unittest.main()
