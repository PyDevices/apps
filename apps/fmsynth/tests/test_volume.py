# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The volume and its limiter, between the synth and the audio out.

    python -m unittest tests.test_volume
    micropython tests/test_volume.py

The checks of the sound need ``audiovoices`` and ``audiotone`` (audiodsp) and
are skipped without them; the rest run on the silent engine too.
"""

import math
import sys
import unittest
from array import array

# No os.path, so that this also runs on MicroPython.
HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)

from fmsynth.app import VOLUME_STEP, VOLUME_STEPS, volume_db, volume_text  # noqa: E402
from fmsynth.engine import CEILING_DB, VOLUME_DEFAULT, VOLUME_MAX, VOLUME_MIN, Engine  # noqa: E402

try:
    import audiocore
    import audiovoices  # noqa: F401
except ImportError:
    audiocore = None

BANK = ROOT + "/fmsynth/patches/fmsynth-01.syx"
#: The bank's loudest sixteen notes: DRAWBAR 6, a chromatic cluster from F#1.
LOUDEST = 21
CLUSTER = tuple(range(30, 46))


def pull(node, blocks):
    out = array("h")
    for _ in range(blocks):
        chunk = bytes(audiocore.get_buffer(node)[1])
        out.extend(array("h", chunk))
    return out


def peak(samples):
    return max(max(samples), -min(samples))


def db(value):
    return 20 * math.log10(value / 32768) if value else -200.0


def playing(slot, notes, velocity, volume=VOLUME_DEFAULT):
    """An engine with *notes* held, and the same notes on a bare synth."""
    engine = Engine()
    with open(BANK, "rb") as f:
        patch = audiovoices.Patch.bank(f.read())[slot]
    engine.synth.patch = patch
    engine.set_volume(volume)
    bare = audiovoices.Synth(voices=engine.voices, sample_rate=engine.sample_rate, channel_count=1)
    bare.patch = patch
    for note in notes:
        engine.press(note, velocity)
        bare.press(note, velocity)
    return engine, bare


class FakeTimer:
    def __init__(self, callback):
        self.callback = callback
        self.running = True

    def deinit(self):
        self.running = False


class FakeScope:
    def __init__(self):
        self.timers = []

    def after(self, ms, callback):
        self.timers.append((ms, FakeTimer(callback)))
        return self.timers[-1][1]


class FakeLimiter:
    def __init__(self):
        self.calls = []

    def set(self, **options):
        self.calls.append(options)


class StepsTest(unittest.TestCase):
    def test_the_knob_goes_from_off_to_plus_18_and_starts_at_plus_12(self):
        self.assertEqual(volume_db(0), None)
        self.assertEqual(volume_db(1), VOLUME_MIN)
        self.assertEqual(volume_db(VOLUME_STEP), 12)
        self.assertEqual(volume_db(VOLUME_STEPS), VOLUME_MAX)
        self.assertEqual(VOLUME_MAX, 18)

    def test_it_reads_in_db(self):
        self.assertEqual(volume_text(0), "OFF")
        self.assertEqual(volume_text(VOLUME_STEP), "+12dB")
        self.assertEqual(volume_text(VOLUME_STEP - 12), "0dB")
        self.assertEqual(volume_text(VOLUME_STEP - 15), "-3dB")


class EngineVolumeTest(unittest.TestCase):
    def test_it_starts_at_the_default_and_takes_another(self):
        engine = Engine()
        self.assertEqual(engine.volume, VOLUME_DEFAULT)
        engine.set_volume(-6)
        self.assertEqual(engine.volume, -6)
        engine.set_volume(None)
        self.assertEqual(engine.volume, None)

    def test_out_of_range_is_refused(self):
        engine = Engine()
        for bad in (VOLUME_MAX + 1, VOLUME_MIN - 1):
            self.assertRaises(ValueError, engine.set_volume, bad)
        self.assertEqual(engine.volume, VOLUME_DEFAULT)

    def live(self):
        """An engine that thinks it is playing, with a limiter that records."""
        engine = Engine(FakeScope())
        engine._limiter = FakeLimiter()
        engine._out = object()
        return engine, engine._limiter.calls, engine.scope.timers

    def test_turned_up_the_threshold_goes_down_with_the_gain(self):
        engine, calls, timers = self.live()
        engine.set_volume(15)
        self.assertEqual(calls, [{"threshold_db": CEILING_DB - 15, "makeup_db": 15}])
        self.assertEqual(timers, [])

    def test_turned_down_while_playing_the_gain_goes_first(self):
        engine, calls, timers = self.live()
        engine.set_volume(6)
        self.assertEqual(calls, [{"makeup_db": 6}])
        self.assertEqual(len(timers), 1)
        timers[0][1].callback()
        self.assertEqual(calls[-1], {"threshold_db": CEILING_DB - 6})

    def test_a_turn_back_up_before_it_settled_doesnt_raise_the_threshold_early(self):
        engine, calls, timers = self.live()
        engine.set_volume(0)
        engine.set_volume(3)
        self.assertFalse(timers[0][1].running)
        # Still under where the threshold stands (for +12): the gain alone.
        self.assertEqual(calls, [{"makeup_db": 0}, {"makeup_db": 3}])
        timers[1][1].callback()
        self.assertEqual(calls[-1], {"threshold_db": CEILING_DB - 3})

    def test_off_is_the_gain_alone_and_cancels_what_was_waiting(self):
        engine, calls, timers = self.live()
        engine.set_volume(6)
        engine.set_volume(None)
        self.assertFalse(timers[0][1].running)
        self.assertEqual(list(calls[-1]), ["makeup_db"])
        self.assertTrue(calls[-1]["makeup_db"] <= -100)


@unittest.skipIf(audiocore is None, "audiovoices isn't installed")
class SoundTest(unittest.TestCase):
    def test_one_note_comes_out_12_db_louder(self):
        engine, bare = playing(0, (60,), 100)
        # The limiter looks 1 ms ahead, so its sound is 48 frames late.
        loud = db(peak(pull(engine.output, 190)))
        quiet = db(peak(pull(bare, 190)))
        self.assertTrue(abs(loud - quiet - 12.0) < 0.1, (quiet, loud))
        self.assertTrue(quiet < -24)

    def test_the_loudest_chord_stops_under_full_scale(self):
        for volume in (VOLUME_DEFAULT, VOLUME_MAX):
            engine, bare = playing(LOUDEST, CLUSTER, 127, volume)
            out = pull(engine.output, 380)
            raw = db(peak(pull(bare, 380)))
            self.assertTrue(raw + volume > 6, "the chord would clip by more than 6 dB")
            top = db(peak(out))
            self.assertTrue(CEILING_DB - 1.5 < top <= CEILING_DB + 0.01, (volume, top))
            self.assertEqual(len([v for v in out if v >= 32767 or v <= -32767]), 0)

    def test_a_held_chord_isnt_pumped(self):
        # Once the limiter has the chord's measure, the gain it applies
        # moves by under a dB from one fifth of a second to the next.
        engine, bare = playing(LOUDEST, CLUSTER, 127)
        out = pull(engine.output, 760)[48:]
        raw = pull(bare, 760)
        window = 9600
        gains = []
        for start in range(48000, len(out) - window, window):
            a = sum(v * v for v in raw[start:start + window])
            b = sum(v * v for v in out[start:start + window])
            gains.append(10 * math.log10(b / a))
        steps = [abs(gains[i + 1] - gains[i]) for i in range(len(gains) - 1)]
        self.assertTrue(max(steps) < 1.0, steps)
        self.assertTrue(max(gains) < 11.0, "the limiter is at work on this chord")

    def test_off_is_silence(self):
        engine, _bare = playing(0, (60,), 127, None)
        pull(engine.output, 20)  # the gain takes 20 ms to walk down
        self.assertEqual(peak(pull(engine.output, 40)), 0)

    def test_the_engine_plays_its_output(self):
        engine = Engine()
        self.assertTrue(engine.output is not engine.synth)
        self.assertEqual(engine.output.sample_rate, engine.sample_rate)
        self.assertEqual(engine.output.channel_count, 1)


if __name__ == "__main__":
    unittest.main()
