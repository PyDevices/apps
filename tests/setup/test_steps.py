# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run the built-in Setup steps on CPython and Unix MicroPython."""

from pathlib import Path
import sys

from _harness import ContractCase, need_micropython, run

CONTRACT = Path(__file__).with_name("steps_contract.py")


class BuiltinStepsTest(ContractCase):
    def test_cpython_steps(self):
        self.assertPasses(run([sys.executable, CONTRACT], timeout=15))

    def test_micropython_steps(self):
        self.assertPasses(run([need_micropython(self), CONTRACT], timeout=15))
