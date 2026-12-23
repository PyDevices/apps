# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that the tests run against the checkout in the parent and child."""

from importlib import import_module
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def check_sources():
    for name, relative in (
        ("apps", "apps/__init__.py"),
        ("applibs.app", "lib/applibs/app/__init__.py"),
        ("applibs.setup", "lib/applibs/setup/__init__.py"),
    ):
        module = import_module(name)
        origin = Path(module.__file__).resolve() if module.__file__ else None
        expected = ROOT / relative
        if origin != expected:
            raise AssertionError(f"{name} resolved to {origin}, expected {expected}")
        print(f"{name} loaded from {origin}")


class SourcesTest(unittest.TestCase):
    def test_discovery_uses_checkout(self):
        import _harness  # noqa: F401

        check_sources()

    def test_contract_uses_checkout(self):
        from _harness import run

        result = run([sys.executable, __file__], timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout, end="")


if __name__ == "__main__":
    check_sources()
