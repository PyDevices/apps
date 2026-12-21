# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Eye Camera's main.py starts Wi-Fi with no secrets.py on the board.

main.py runs here beside stand-ins for appdev and applibs.app that only log
their calls, on CPython and on MicroPython. Wi-Fi starts once, after Eye Camera
has booted, so the picture doesn't wait for the radio.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _harness import TESTS, need_micropython

MAIN = TESTS.parents[1] / "apps" / "eyecam" / "main.py"

LOG = '''

def log(what):
    with open(%r, "a") as f:
        f.write(what + "\\n")
'''
APP = '''

class Shell:
    def __init__(self, launcher):
        pass


class Launcher:
    def __init__(self, app):
        pass

    def scan(self, folder):
        log("scan:" + folder)

    def boot(self, name):
        log("boot:" + name)


def run_pending_script():
    return False


def host():
    return "board"


def serve(app):
    log("serve")
'''
WIFI = '''

def boot():
    log("wifi")
'''
APPDEV = '''

class lvgl:
    @staticmethod
    def start():
        return None
'''
# No secrets.py on the board. On CPython this also hides the standard library's.
NO_SECRETS = 'raise ImportError("no module named secrets")\n'


class EyeCameraBoot(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="eyecam-boot-")
        self.addCleanup(shutil.rmtree, self.work)
        self.lib = os.path.join(self.work, "lib")
        self.log = os.path.join(self.work, "calls.log")
        log = LOG % self.log
        for name, text in (
            ("applibs/app/__init__.py", log + APP),
            ("applibs/app/wifi.py", log + WIFI),
            ("appdev.py", APPDEV),
            ("secrets.py", NO_SECRETS),
        ):
            path = os.path.join(self.lib, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
        shutil.copy(MAIN, os.path.join(self.work, "main.py"))

    def check(self, interpreter, path_variable):
        env = dict(os.environ, **{path_variable: self.lib})
        done = subprocess.run([interpreter, "main.py"], cwd=self.work, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ["scan:apps", "boot:eyecam", "wifi", "serve"])

    def test_wifi_starts_after_eye_camera_on_cpython(self):
        self.check(sys.executable, "PYTHONPATH")

    def test_wifi_starts_after_eye_camera_on_micropython(self):
        self.check(need_micropython(self), "MICROPYPATH")


if __name__ == "__main__":
    unittest.main()
