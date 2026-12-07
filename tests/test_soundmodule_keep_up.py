# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""``Module.keep_up``: the polyphony follows what the processor can render.

    python -m unittest tests.test_soundmodule_keep_up

Stand-ins for the voices and the pump, so it needs no audio libraries.
"""

import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "lib"))

from soundmodule import engine  # noqa: E402


class Pool:
    """``soundfont.Voices``' count, and nothing else."""

    def __init__(self, count):
        self.voice_count = count


class Pump:
    """``audiodev.pump``: a health() whose busy time the test sets."""

    def __init__(self):
        self.busy_us = self.audio_us = 0
        self.has_busy = True

    def health(self):
        if not self.has_busy:
            return {"starved": 0}
        return {"busy_us": self.busy_us, "audio_us": self.audio_us}

    def run(self, ms, share):
        self.audio_us += ms * 1000
        self.busy_us += int(ms * 1000 * share)


def module(voices=48):
    m = engine.Module(48000, 2, create=lambda *a, **k: None, mixer=object(), effects=False, voices=voices)
    m.voice_pool = Pool(voices)
    return m


class KeepUp(unittest.TestCase):
    def test_a_load_too_heavy_drops_voices_down_to_the_fewest(self):
        m = module(48)
        counts = [m.keep_up(0.95) for _ in range(6)]
        self.assertEqual(counts, [40, 32, 24, 16, 16, 16])

    def test_a_calm_stretch_gives_them_back_up_to_the_count_asked_for(self):
        m = module(48)
        m.keep_up(0.95)
        m.keep_up(0.95)
        counts = [m.keep_up(0.3) for _ in range(engine.CALM * 5)]
        self.assertEqual(counts[engine.CALM - 1], 36)
        self.assertEqual(counts[-1], 48, "never above the count asked for")
        self.assertEqual(max(counts), 48)

    def test_a_load_in_between_holds_the_count_and_restarts_the_calm(self):
        m = module(48)
        m.keep_up(0.95)
        for _ in range(engine.CALM - 1):
            m.keep_up(0.3)
        self.assertEqual(m.keep_up(0.7), 40)
        for _ in range(engine.CALM - 1):
            self.assertEqual(m.keep_up(0.3), 40, "the calm starts again after a busier call")

    def test_a_count_set_by_hand_is_the_new_ceiling(self):
        m = module(48)
        m.voice_count = 24
        for _ in range(engine.CALM * 3):
            m.keep_up(0.1)
        self.assertEqual(m.voice_pool.voice_count, 24)

    def test_the_pumps_busy_time_is_the_load(self):
        pump = Pump()
        old, engine._pump = engine._pump, pump
        try:
            m = module(48)
            pump.run(500, 0.5)
            self.assertEqual(m.keep_up(), 48, "the first call only takes a reading")
            pump.run(500, 0.9)
            self.assertEqual(m.keep_up(), 40)
            pump.run(500, 0.8)
            self.assertEqual(m.keep_up(), 40)
            pump.audio_us = pump.busy_us = 0  # the pump started again, on another output
            self.assertEqual(m.keep_up(), 40, "a restart is a new reading, not a load")
            pump.run(500, 0.95)
            self.assertEqual(m.keep_up(), 32)
        finally:
            engine._pump = old

    def test_a_pump_that_does_not_report_its_busy_time_changes_nothing(self):
        pump = Pump()
        pump.has_busy = False
        old, engine._pump = engine._pump, pump
        try:
            m = module(48)
            self.assertEqual([m.keep_up() for _ in range(3)], [48, 48, 48])
        finally:
            engine._pump = old

    def test_without_shared_voices_there_is_nothing_to_fit(self):
        m = module(48)
        m.voice_pool = None
        self.assertIsNone(m.keep_up(0.99))


if __name__ == "__main__":
    unittest.main()
