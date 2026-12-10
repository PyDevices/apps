# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Drive the whole panel with no window: runs panel_check.py on CPython.

panel_check.py needs LVGL and applibs.ui.controls. applibs.ui.controls comes from this
repository's ``lib/``; with no LVGL the test is skipped, loudly, and
``FMSYNTH_REQUIRE=1`` makes that a failure.
"""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
APPS = TESTS.parents[1]
LIB = APPS.parent / "lib"

try:
    import lvgl  # noqa: F401

    HAVE_LVGL = True
except ImportError:
    HAVE_LVGL = False


class PanelTest(unittest.TestCase):
    def test_panel_check(self):
        if not HAVE_LVGL:
            if os.environ.get("FMSYNTH_REQUIRE") == "1":
                self.fail("LVGL isn't installed")
            self.skipTest("LVGL isn't installed: pip install omnipython-lvgl")
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            p for p in (str(APPS), str(LIB), str(TESTS), env.get("PYTHONPATH", "")) if p
        )
        env.setdefault("SDL_VIDEODRIVER", "dummy")
        with tempfile.TemporaryDirectory() as save_dir:
            run = subprocess.run(
                [sys.executable, str(TESTS / "panel_check.py"), save_dir],
                cwd=save_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=300,
            )
        out = run.stdout + run.stderr
        self.assertEqual(run.returncode, 0, out[-3000:])
        self.assertIn("RESULT OK", out)


if __name__ == "__main__":
    unittest.main()
