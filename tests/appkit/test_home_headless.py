# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A board with no screen and no remote password keeps running Home's main.py.

Its browser display needs a password. Without one, ``load_board_config`` raises
``RuntimeError`` once Wi-Fi is up; main.py used to let that end the program at
the REPL. It now says why once and keeps serving Setup and the console. main.py
runs here beside stand-ins for applibs.app, its Wi-Fi module and appdev that log
what they are asked to do, on CPython and on MicroPython.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _harness import TESTS, need_micropython

MAIN = TESTS.parents[1] / "apps" / "home" / "main.py"

# A board whose board_config has no display, applibs.app on it, Wi-Fi joined.
APPKIT = '''
def run_pending_script():
    return False


def host():
    return "board"


def serve():
    open(LOG, "a").write("serve\\n")
'''
WIFI = '''
def boot():
    pass


def ip():
    return "192.0.2.10"
'''
APPDEV = '''
class App:
    def __init__(self, config):
        open(LOG, "a").write("App\\n")


def load_board_config():
    raise RuntimeError("Set OMNIPYTHON_REMOTE_PASSWORD in settings.toml")
'''


class HomeHeadless(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="home-headless-")
        self.addCleanup(shutil.rmtree, self.work)
        self.lib = os.path.join(self.work, "lib")
        self.log = os.path.join(self.work, "calls.log")
        os.makedirs(os.path.join(self.lib, "applibs", "app"))
        head = "LOG = %r\n" % self.log
        for name, body in (
            ("applibs/app/__init__.py", APPKIT),
            ("applibs/app/wifi.py", WIFI),
            ("appdev.py", APPDEV),
            ("board_config.py", "display_drv = None\n"),
        ):
            with open(os.path.join(self.lib, *name.split("/")), "w") as f:
                f.write(head + body)
        open(os.path.join(self.lib, "applibs", "__init__.py"), "w").close()
        shutil.copy(MAIN, os.path.join(self.work, "main.py"))

    def check(self, interpreter, path_variable):
        env = dict(os.environ, **{path_variable: self.lib})
        done = subprocess.run([interpreter, "main.py"], cwd=self.work, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.count("OMNIPYTHON_REMOTE_PASSWORD"), 1, done.stdout)
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ["serve"])

    def test_no_password_keeps_serving_on_cpython(self):
        self.check(sys.executable, "PYTHONPATH")

    def test_no_password_keeps_serving_on_micropython(self):
        self.check(need_micropython(self), "MICROPYPATH")


if __name__ == "__main__":
    unittest.main()
