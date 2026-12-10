# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's assistant servers: `assistants_checks.py` on CPython and MicroPython,
and each of its plants failing it.

    python -m unittest discover -s tests/appkit -p test_assistants.py
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CHECKS = TESTS / "assistants_checks.py"
PLANTS = ("no_check", "first_when_none", "needs_ignored", "no_move", "move_every_time", "choice_left_behind",
          "backline_model_lost", "not_on_boards", "not_in_browsers")
#: What the move says, once for each part of the checks that has something to move.
MOVED = (
    "moved Huey's box:5000, Huey's DeepInfra into",
    "moved Backline's songs:8000 into",
    "moved Huey's box:5000, Backline's api.deepinfra.com into",
    "Backline keeps asking for bigger, as model in",
    "made ",
)


def _run(interpreter, plant=None):
    extra = {"ASSISTANTS_PLANT": plant} if plant else None
    return run([*interpreter, CHECKS], timeout=120, extra_env=extra)


class _Both:
    def interpreter(self):
        raise NotImplementedError

    def test_the_checks_pass(self):
        r = _run(self.interpreter())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for line in MOVED:
            self.assertIn(line, r.stdout, "the move doesn't say so: " + line)

    def test_each_plant_fails_them(self):
        interpreter = self.interpreter()
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(interpreter, plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class AssistantsCPython(_Both, unittest.TestCase):
    def interpreter(self):
        return [sys.executable]


class AssistantsMicroPython(_Both, unittest.TestCase):
    def interpreter(self):
        return [need_micropython(self)]


if __name__ == "__main__":
    unittest.main()
