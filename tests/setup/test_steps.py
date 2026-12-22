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

    def test_assistants_can_import_without_lvgl(self):
        code = """
import sys
sys.modules["lvgl"] = None
from applibs.app import assistants
from applibs import app

def use_shell():
    return app.Shell

def choose_home():
    app._use_home(None)

for use in (use_shell, app.run, choose_home):
    try:
        use()
    except ImportError as exc:
        assert exc.name == "lvgl", exc
    else:
        raise AssertionError("the missing LVGL dependency was ignored")
print("Headless assistant import: 0 failed")
"""
        self.assertPasses(run([sys.executable, "-c", code], timeout=15))
