# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Apps following their kinds: `follow_contract.py` on CPython and
MicroPython, and each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_follow.py
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "follow_contract.py"
PLANTS = (
    "forgets_to_unfollow",
    "every_event",
    "synth_deaf",
    "midi_deaf",
    "synthstation_unpinned",
    "weather_deaf",
    "pick_ignored",
    "mp3_deaf",
    "board_synth_deaf",
    "midiengine_midi_deaf",
    "midiengine_board_deaf",
    "midiengine_takes_port",
    "cast_deaf",
    "cast_finds_nothing",
    "cast_keeps_searching",
    "cast_finds_once",
    "cast_drops_desktop",
    "cast_hides_found",
    "cast_ignores_streams",
    "cast_skips_renderers",
    "stompbox_deaf",
    "spotify_deaf",
    "spotify_leaks",
    "medialink_walkie_talkie_deaf",
    "medialink_baby_monitor_deaf",
    "medialink_doorbell_deaf",
    "medialink_hands_free_deaf",
    "medialink_surveillance_camera_deaf",
    "medialink_video_doorbell_deaf",
    "medialink_videophone_deaf",
    "sound_keeps_old",
    "hostcamera_deaf",
    "medialink_surveillance_camera_camera_deaf",
    "medialink_video_doorbell_camera_deaf",
    "medialink_videophone_camera_deaf",
    "camera_keeps_old",
    "sound_cuts_turn",
)
#: The plants whose checks need no LVGL: every other one skips without it.
PLAIN_PLANTS = ("forgets_to_unfollow", "every_event", "synth_deaf", "midi_deaf", "synthstation_unpinned", "weather_deaf",
                "pick_ignored", "stompbox_deaf", "spotify_deaf", "spotify_leaks")
SCREEN_PLANTS = tuple(p for p in PLANTS if p not in PLAIN_PLANTS)


def _run(case, interpreter, plant=None):
    extra = {"FOLLOW_PLANT": plant} if plant else None
    r = run([*interpreter, CONTRACT], timeout=180, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class FollowCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(" 0 failed", r.stdout)

    def test_each_plant_fails_it(self):
        out = _run(self, [sys.executable]).stdout
        screens = "SKIPPED: the" not in out
        stompbox = "SKIPPED: Stompbox" not in out  # needs audiodsp's audiocore
        for plant in PLANTS:
            if plant in SCREEN_PLANTS and not screens:
                continue
            if plant == "stompbox_deaf" and not stompbox:
                continue
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("FAILED", r.stdout)


class FollowMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=8M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(" 0 failed", r.stdout)


if __name__ == "__main__":
    unittest.main()
