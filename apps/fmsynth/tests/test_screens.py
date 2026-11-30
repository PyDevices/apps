# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Every page at 800 x 480 and on bigger screens, and the refusal on smaller ones.

Runs screens.py on CPython for each size. It needs LVGL; with none the test
is skipped, loudly, and ``FMSYNTH_REQUIRE=1`` makes that a failure.
"""

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
APP = TESTS.parent
APPS = TESTS.parents[1]
LIB = APPS.parent / "lib"
sys.path.insert(0, str(APPS))

try:
    import lvgl  # noqa: F401

    HAVE_LVGL = True
except ImportError:
    HAVE_LVGL = False

#: Sizes the panel must open on, as boards and windows have them.
FITS = ((800, 480), (1024, 600), (1280, 800))
#: Sizes it must refuse: a screen one pixel short each way, a common smaller
#: one, and 800 x 480 turned on its side.
REFUSES = ((799, 480), (800, 479), (480, 320), (480, 800))


def _screens(width, height, out_dir):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(APPS), str(LIB), str(TESTS), env.get("PYTHONPATH", "")) if p)
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    return subprocess.run(
        [sys.executable, str(TESTS / "screens.py"), out_dir, str(width), str(height)],
        cwd=out_dir,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


class ScreensTest(unittest.TestCase):
    def setUp(self):
        if not HAVE_LVGL:
            if os.environ.get("FMSYNTH_REQUIRE") == "1":
                self.fail("LVGL isn't installed")
            self.skipTest("LVGL isn't installed: pip install omnipython-lvgl")

    def test_app_json_says_the_same_size(self):
        import fmsynth

        with open(APP / "app.json") as f:
            info = json.load(f)
        self.assertEqual(tuple(info["screen"]), fmsynth.SCREEN)

    def test_every_page_fits(self):
        for width, height in FITS:
            with self.subTest(size=(width, height)), tempfile.TemporaryDirectory() as out_dir:
                run = _screens(width, height, out_dir)
                out = run.stdout + run.stderr
                self.assertEqual(run.returncode, 0, out[-3000:])
                self.assertIn("RESULT OK", out)
                self.assertNotIn("page refused", out)
                self.assertIn("page channels", out)

    def test_smaller_screens_are_refused(self):
        for width, height in REFUSES:
            with self.subTest(size=(width, height)), tempfile.TemporaryDirectory() as out_dir:
                run = _screens(width, height, out_dir)
                out = run.stdout + run.stderr
                self.assertEqual(run.returncode, 0, out[-3000:])
                self.assertIn("page refused", out)
                self.assertIn("FM Synth needs a screen of at least 800 x 480; this one is %d x %d." % (width, height), out)
                self.assertIn("RESULT OK", out)


if __name__ == "__main__":
    unittest.main()
