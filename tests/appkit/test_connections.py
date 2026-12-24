# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's connections: `connections_checks.py` on CPython and MicroPython,
and each of its plants failing it.

    python -m unittest discover -s tests/appkit -p test_connections.py
"""

import sys
import unittest

from _harness import OMNIPYTHON_LIB, TESTS, need_micropython, run

CHECKS = TESTS / "connections_checks.py"
PLANTS = ("no_wifi", "board_finds_rokus", "board_skips_audio", "board_without_midi", "noisy_absence", "starts_usb_host", "never_starts_usb_host", "browser_gets_nothing", "phone_gets_nothing", "unnamed_tabs", "browser_without_audio", "browser_without_gamepads", "browser_without_serial", "page_forgets", "no_host_camera", "board_without_camera", "board_without_cast_targets", "data_forgets", "ticks_forgotten", "keeps_ignored", "net_kept", "no_device_roles", "board_without_serial", "sink_needs_source", "board_without_lora", "no_host_medialink", "host_without_renderers")


def _routes_headless():
    # An omnipython whose audiodev routes a board with no audio of its own.
    if OMNIPYTHON_LIB is None:
        return False
    try:
        return "NOWHERE" in (OMNIPYTHON_LIB / "audiodev" / "endpoints.py").read_text()
    except OSError:
        return False


if _routes_headless():
    PLANTS += ("headless_silent",)


def _run(interpreter, plant=None):
    extra = {"CONNECTIONS_PLANT": plant} if plant else None
    return run([*interpreter, CHECKS], timeout=120, extra_env=extra)


class ConnectionsCPython(unittest.TestCase):
    def test_the_checks_pass(self):
        r = _run([sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_them(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run([sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class ConnectionsMicroPython(unittest.TestCase):
    def test_the_checks_pass(self):
        r = _run([need_micropython(self)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_them(self):
        interpreter = need_micropython(self)
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run([interpreter], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
