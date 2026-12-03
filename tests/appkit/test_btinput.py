# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""appkit's btinput: `btinput_contract.py` on CPython and MicroPython, and
each plant in its ``PLANTS`` failing it.

    python -m unittest discover -s tests/appkit -p test_btinput.py

It runs omnipython's real ``bthid``, with bledev's report decoder, from
``$OMNIPYTHON_DIR`` or the checkout ``OMNIPYTHON_LIB`` belongs to, and
endpointkit from the same checkout. Without them, or without LVGL on the
interpreter, it skips.
"""

import os
import sys
import unittest
from pathlib import Path

from _harness import OMNIPYTHON_LIB, TESTS, need_micropython, run

CONTRACT = TESTS / "btinput_contract.py"
PLANTS = ("drops_keys", "always_reading", "no_shift", "click_lost", "moves_lost")


def _omnipython():
    explicit = os.environ.get("OMNIPYTHON_DIR")
    if explicit:
        return Path(explicit)
    return OMNIPYTHON_LIB.parent if OMNIPYTHON_LIB is not None else None


def setUpModule():
    global _env
    omni = _omnipython()
    if omni is None or not (omni / "lib" / "bthid.py").is_file():
        raise unittest.SkipTest("no omnipython checkout with lib/bthid.py: set OMNIPYTHON_DIR")
    _env = {"BTINPUT_OMNIPYTHON_LIB": str(omni / "lib"),
            "BTINPUT_ENDPOINTKIT": str(omni / "packages" / "endpointkit")}


def _run(case, interpreter, plant=None):
    extra = dict(_env)
    if plant:
        extra["BTINPUT_PLANT"] = plant
    r = run([*interpreter, CONTRACT], timeout=120, extra_env=extra)
    if r.returncode == 2:
        case.skipTest(r.stdout.strip())
    return r


class BtInputCPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [sys.executable])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [sys.executable], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class BtInputMicroPython(unittest.TestCase):
    def test_the_contract_holds(self):
        r = _run(self, [need_micropython(self), "-X", "heapsize=16M"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_plant_fails_it(self):
        for plant in PLANTS:
            with self.subTest(plant=plant):
                r = _run(self, [need_micropython(self), "-X", "heapsize=16M"], plant)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
