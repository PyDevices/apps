# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The first screen a board opens on: Home on 320 by 240 and up, Clock on
anything smaller, round screens and 240 by 320 portrait ones included.

    python -m unittest discover -s tests/appkit -p test_home_choice.py
"""

import os
import shutil
import sys
import unittest

from _harness import TESTS, need_micropython, run

CONTRACT = TESTS / "home_choice_contract.py"
CASES = (
    ("320x240", False, "home"),
    ("480x320", False, "home"),
    ("800x480", False, "home"),
    ("170x320", False, "clock"),
    ("240x320", False, "clock"),
    ("320x170", False, "clock"),
    ("160x128", False, "clock"),
    ("240x240", True, "clock"),
    ("466x466", True, "clock"),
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

    def _check_board_launcher(self, interpreter):
        r = run([*interpreter, CONTRACT], timeout=60, extra_env={"CHOICE_BOARD_LAUNCHER": "1"})
        if r.returncode == 2:
            self.skipTest(r.stdout.strip())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "link", r.stdout)

    def test_board_launcher_on_cpython(self):
        self._check_board_launcher([sys.executable])

    def test_board_launcher_on_micropython(self):
        self._check_board_launcher([need_micropython(self), "-X", "heapsize=8M"])

    def _check_old_main(self, interpreter):
        for legacy in ("leftover", "removed"):
            with self.subTest(watch=legacy):
                extra = {"CHOICE_SIZE": "240x240", "CHOICE_ROUND": "1", "CHOICE_LEGACY": legacy}
                r = run([*interpreter, CONTRACT], timeout=60, extra_env=extra)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip().splitlines()[-1], "clock", r.stdout)

    def test_old_main_on_cpython(self):
        self._check_old_main([sys.executable])

    def test_old_main_on_micropython(self):
        self._check_old_main([need_micropython(self), "-X", "heapsize=8M"])

    def test_old_main_on_circuitpython(self):
        interpreter = os.getenv("OMNIPYTHON_CIRCUITPYTHON") or shutil.which("circuitpython")
        if interpreter is None:
            self.skipTest("no CircuitPython binary")
        self._check_old_main([interpreter, "-X", "heapsize=8M"])


if __name__ == "__main__":
    unittest.main()
