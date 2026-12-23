# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run the Setup contract on CPython and Unix MicroPython."""

from pathlib import Path
import sys

from _appkit import ContractCase, need_micropython, run

CONTRACT = Path(__file__).with_name("setup_contract.py")


class SetupTest(ContractCase):
    def test_cpython_setup(self):
        self.assertPasses(run([sys.executable, CONTRACT], timeout=15))

    def test_micropython_setup(self):
        self.assertPasses(run([need_micropython(self), CONTRACT], timeout=15))


class SetupWebTest(ContractCase):
    def test_cpython_web(self):
        self.assertPasses(run([sys.executable, CONTRACT.with_name("web_contract.py")], timeout=15))

    def test_micropython_web(self):
        self.assertPasses(run([need_micropython(self), CONTRACT.with_name("web_contract.py")], timeout=15))


class SetupWebImportTest(ContractCase):
    def test_cpython_web_import(self):
        self.assertPasses(run([sys.executable, CONTRACT.with_name("web_import_contract.py")], timeout=15))

    def test_micropython_web_import(self):
        self.assertPasses(run([need_micropython(self), CONTRACT.with_name("web_import_contract.py")], timeout=15))


class SetupPortalTest(ContractCase):
    def test_cpython_portal(self):
        self.assertPasses(run([sys.executable, CONTRACT.with_name("portal_contract.py")], timeout=15))

    def test_micropython_portal(self):
        self.assertPasses(run([need_micropython(self), CONTRACT.with_name("portal_contract.py")], timeout=15))
