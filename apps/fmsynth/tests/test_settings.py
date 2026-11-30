# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The settings file: saved once a change settles, loaded back, and the
defaults when it is missing or broken.

Run with `python -m unittest tests.test_settings` from the folder root, or on
MicroPython with its `unittest` on the path: `micropython tests/test_settings.py`.
"""

import os
import sys
import unittest

HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)

from fmsynth import settings  # noqa: E402

TMP = (os.getenv("TMPDIR") if hasattr(os, "getenv") else None) or "/tmp"
FOLDER = TMP.rstrip("/") + "/fmsynth-settings-test"


class Clock:
    def __init__(self):
        self.now = 1000

    def __call__(self):
        return self.now


def _clear():
    try:
        names = os.listdir(FOLDER)
    except OSError:
        os.mkdir(FOLDER)
        return
    for name in names:
        os.remove(FOLDER + "/" + name)


def _write(text):
    with open(FOLDER + "/" + settings.FILE, "w") as f:
        f.write(text)


class TestSettings(unittest.TestCase):
    def setUp(self):
        _clear()
        self.clock = Clock()
        self.s = settings.Settings(FOLDER, ticks=self.clock)

    def values(self, **changes):
        v = dict(settings.DEFAULTS)
        v.update(changes)
        return v

    def test_missing_file_gives_the_defaults(self):
        self.assertEqual(self.s.load(), settings.DEFAULTS)

    def test_a_change_is_written_once_it_settles(self):
        self.s.load()
        for step in range(40, 61):  # a knob turned through twenty notches
            self.s.update(self.values(volume=step))
            self.clock.now += 50
        self.assertEqual(self.s.writes, 0)
        self.s.update(self.values(volume=60))
        self.assertEqual(self.s.writes, 0)
        self.clock.now += settings.SETTLE_MS
        self.s.update(self.values(volume=60))
        self.assertEqual(self.s.writes, 1)
        self.s.update(self.values(volume=60))
        self.clock.now += settings.SETTLE_MS
        self.s.update(self.values(volume=60))
        self.assertEqual(self.s.writes, 1, "an unchanged setting isn't written again")
        self.assertEqual(settings.Settings(FOLDER).load()["volume"], 60)

    def test_save_and_load(self):
        kept = self.values(channel=5, ble=True, volume=48, bank="fmsynth-01.syx", slot=7)
        self.s.flush(kept)
        self.assertEqual(settings.Settings(FOLDER).load(), kept)
        self.assertFalse(settings.FILE + ".new" in os.listdir(FOLDER))

    def test_flush_writes_what_waits(self):
        self.s.load()
        self.s.update(self.values(channel=3))
        self.s.flush()
        self.assertEqual(settings.Settings(FOLDER).load()["channel"], 3)

    def test_a_broken_file_gives_the_defaults(self):
        _write('{"channel": 5, "ble": tr')
        self.assertEqual(self.s.load(), settings.DEFAULTS)
        _write("[1, 2]")
        self.assertEqual(settings.Settings(FOLDER).load(), settings.DEFAULTS)

    def test_unknown_keys_are_dropped_and_missing_ones_defaulted(self):
        _write('{"channel": 9, "colour": "red"}')
        self.assertEqual(self.s.load(), self.values(channel=9))

    def test_a_write_cut_short_leaves_the_new_copy(self):
        # Reset after the old file was removed and before the rename.
        with open(FOLDER + "/" + settings.FILE + ".new", "w") as f:
            f.write('{"channel": 2}')
        self.assertEqual(self.s.load()["channel"], 2)

    def test_no_folder_keeps_nothing(self):
        s = settings.Settings(None)
        s.flush(self.values(channel=4))
        self.assertEqual(s.load(), settings.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
