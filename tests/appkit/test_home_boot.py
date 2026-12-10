# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home's main.py finishes an update a reset stopped before it loads applibs.app.

omip leaves a note, ``.omip-swap`` in the library folder, while it puts a set
of packages in place, and importing omip finishes the set. main.py runs here
beside a stand-in omip and applibs.app that only log their import, on CPython and
on MicroPython.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _harness import TESTS, need_micropython

MAIN = TESTS.parents[1] / "apps" / "home" / "main.py"

# Each logs its import; applibs.app's run_pending_script returns True, as it does
# after a script app, so main.py stops there and opens no display.
OMIP = 'open(LOG, "a").write("omip\\n")\n'
APPKIT = 'open(LOG, "a").write("applibs.app\\n")\n\n\ndef run_pending_script():\n    return True\n'


class HomeBoot(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="home-boot-")
        self.addCleanup(shutil.rmtree, self.work)
        self.lib = os.path.join(self.work, "lib")
        self.log = os.path.join(self.work, "imports.log")
        os.makedirs(os.path.join(self.lib, "applibs", "app"))
        head = "LOG = %r\n" % self.log
        with open(os.path.join(self.lib, "omip.py"), "w") as f:
            f.write(head + OMIP)
        with open(os.path.join(self.lib, "applibs", "app", "__init__.py"), "w") as f:
            f.write(head + APPKIT)
        shutil.copy(MAIN, os.path.join(self.work, "main.py"))

    def boot(self, interpreter, path_variable):
        env = dict(os.environ, **{path_variable: self.lib})
        done = subprocess.run([interpreter, "main.py"], cwd=self.work, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(self.log) as f:
            return f.read().split()

    def check(self, interpreter, path_variable):
        self.assertEqual(self.boot(interpreter, path_variable), ["applibs.app"], "omip was imported with no swap to finish")
        os.remove(self.log)
        with open(os.path.join(self.lib, ".omip-swap"), "w") as f:
            f.write("{}")
        self.assertEqual(self.boot(interpreter, path_variable), ["omip", "applibs.app"], "omip didn't finish the swap before applibs.app loaded")

    def test_omip_finishes_a_swap_before_appkit_loads_on_cpython(self):
        self.check(sys.executable, "PYTHONPATH")

    def test_omip_finishes_a_swap_before_appkit_loads_on_micropython(self):
        self.check(need_micropython(self), "MICROPYPATH")


if __name__ == "__main__":
    unittest.main()
