# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Clock, the home screen for round and small screens, and the watch's own
apps (Steps, Battery, LoRa): `clock_contract.py` and `clock_apps_contract.py`
on CPython and MicroPython, and each plant in their ``PLANTS`` failing them.

    python -m unittest discover -s tests/appkit -p test_clock.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import tempfile
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "clock_contract.py"
PLANTS = ("no_battery", "own_order", "tap_does_nothing", "face_forgotten", "no_arc", "hidden_listed",
          "classic_first", "glance_in_browser", "glance_on_date", "always_24h", "clock_on_wheel")
APP_CONTRACT = TESTS / "clock_app_contract.py"
APPS_CONTRACT = TESTS / "clock_apps_contract.py"
APPS_PLANTS = ("no_count", "charger_stuck", "radio_left_on", "no_percent")
FILL_CONTRACT = TESTS / "clock_fill_contract.py"
#: The T-Embed's and T-Display-S3's screen each way up, and a round one.
HOME_SCREENS = ({"CLOCK_SIZE": "240"}, {"CLOCK_SIZE": "466"})
FILL_SCREENS = ({"CLOCK_W": "320", "CLOCK_H": "170"}, {"CLOCK_W": "170", "CLOCK_H": "320"},
                {"CLOCK_W": "240", "CLOCK_H": "240", "CLOCK_ROUND": "1"})


def _run(case, interpreter, plant=None, contract=CONTRACT, screen=None, state_dir=None):
    # Each run gets a data root of its own: the saved face and the hidden apps start fresh.
    extra = dict(screen or {})
    if plant:
        extra["CLOCK_PLANT"] = plant
    r = run([*interpreter, contract], timeout=120, extra_env=extra, state_dir=state_dir)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class ClockCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        for screen in HOME_SCREENS:
            with self.subTest(screen=screen):
                r = _run(self, [sys.executable], screen=screen)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_app_face_changes_survive_a_restart(self):
        for size in ("800x480", "480x320"):
            with self.subTest(size=size), tempfile.TemporaryDirectory() as folder:
                for mode in ("choose", "reopen"):
                    r = _run(self, [sys.executable], contract=APP_CONTRACT, state_dir=folder,
                             screen={"CLOCK_SIZE": size, "CLOCK_APP_MODE": mode})
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_watch_face_is_migrated_once(self):
        r = _run(self, [sys.executable], contract=APP_CONTRACT, screen={"CLOCK_APP_MODE": "migrate"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_the_apps_contract_holds(self):
        r = _run(self, [sys.executable], contract=APPS_CONTRACT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_apps_plant_fails_it(self):
        for plant in APPS_PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant, APPS_CONTRACT)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_every_face_fills_the_screen(self):
        for screen in FILL_SCREENS:
            with self.subTest(screen=screen):
                r = _run(self, [sys.executable], contract=FILL_CONTRACT, screen=screen)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_square_background_fails_it(self):
        for screen in FILL_SCREENS[:2]:
            with self.subTest(screen=screen):
                r = _run(self, [sys.executable], "square", FILL_CONTRACT, screen)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class ClockMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        for screen in HOME_SCREENS:
            with self.subTest(screen=screen):
                r = _run(self, [need_micropython(self), "-X", "heapsize=64M"], screen=screen)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_app_face_changes_survive_a_restart(self):
        interpreter = [need_micropython(self), "-X", "heapsize=64M"]
        with tempfile.TemporaryDirectory() as folder:
            for mode in ("choose", "reopen"):
                r = _run(self, interpreter, contract=APP_CONTRACT, state_dir=folder,
                         screen={"CLOCK_APP_MODE": mode})
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_apps_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=64M"], contract=APPS_CONTRACT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_face_fills_the_screen(self):
        for screen in FILL_SCREENS:
            with self.subTest(screen=screen):
                r = _run(self, [need_micropython(self), "-X", "heapsize=64M"], contract=FILL_CONTRACT, screen=screen)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
