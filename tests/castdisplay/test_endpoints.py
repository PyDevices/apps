# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run castdisplay's cast.target checks (endpoints_checks.py) on CPython and unix MicroPython."""

import os
import shutil
import subprocess
import sys
import unittest

import _paths

CHECKS = os.path.join(_paths.HERE, "endpoints_checks.py")
PATHS = [os.path.join(_paths.ROOT, "lib"), os.path.join(_paths.OMNIPYTHON, "packages", "endpointkit"), _paths.OMNIPYTHON_LIB]


def _micropython(case):
    interpreter = os.environ.get("OMNIPYTHON_MICROPYTHON") or shutil.which("micropython")
    if interpreter is None:
        message = "no micropython binary: castdisplay's endpoint checks did NOT run on MicroPython"
        if os.environ.get("OMNIPYTHON_REQUIRE_MICROPYTHON") == "1":
            case.fail(message)
        case.skipTest(message)
    return interpreter


class Endpoints(unittest.TestCase):
    def test_cpython(self):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(PATHS))
        result = subprocess.run([sys.executable, CHECKS], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all checks passed on cpython", result.stdout)

    def test_micropython(self):
        interpreter = _micropython(self)
        # The sources ahead of anything frozen into the build.
        env = dict(os.environ, MICROPYPATH=":".join(PATHS + [".frozen"]))
        result = subprocess.run([interpreter, CHECKS], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all checks passed on micropython", result.stdout)


if __name__ == "__main__":
    unittest.main()
