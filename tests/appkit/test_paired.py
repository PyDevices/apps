# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' paired devices card: `paired_contract.py` on CPython and
MicroPython, and each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_paired.py

It needs LVGL on the interpreter; without it, it skips.
"""

import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "paired_contract.py"
PLANTS = ("forget-all", "no-ask", "stale", "by-address", "every-transport", "unguarded-radio", "blank-page", "any-error-is-off", "half-drawn")


def _run(case, interpreter, plant=None):
    cmd = [*interpreter, CONTRACT] + (["--plant=" + plant] if plant else [])
    r = run(cmd, timeout=120)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class PairedCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertIn("PLANTED " + plant, r.stdout, r.stdout + r.stderr)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class PairedMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("(micropython)", r.stdout)


if __name__ == "__main__":
    unittest.main()
