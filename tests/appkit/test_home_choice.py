# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The first screen a board opens on: Home on 320 by 240 and up, Watch on
anything smaller, round screens and 240 by 320 portrait ones included.

    python -m unittest discover -s tests/appkit -p test_home_choice.py
"""

import sys
import unittest

from _harness import TESTS, run

CONTRACT = TESTS / "home_choice_contract.py"
CASES = (
    ("320x240", False, "home"),
    ("480x320", False, "home"),
    ("800x480", False, "home"),
    ("170x320", False, "watch"),
    ("240x320", False, "watch"),
    ("320x170", False, "watch"),
    ("160x128", False, "watch"),
    ("240x240", True, "watch"),
    ("480x480", True, "watch"),
)


class HomeChoice(unittest.TestCase):
    def test_each_size_gets_its_screen(self):
        for size, round_, want in CASES:
            with self.subTest(size=size, round=round_):
                extra = {"CHOICE_SIZE": size, "CHOICE_ROUND": "1" if round_ else "0"}
                r = run([sys.executable, CONTRACT], timeout=120, extra_env=extra)
                if r.returncode == 2:
                    self.skipTest(r.stdout.strip())
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip().splitlines()[-1], want)


if __name__ == "__main__":
    unittest.main()
