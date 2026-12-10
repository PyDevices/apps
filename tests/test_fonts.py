# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui.controls's Latin-1 fonts: one for every size the now-playing screen can pick.

The file checks need no LVGL. The drawing checks run fonts_contract.py on
CPython and on unix MicroPython, each with lvgl and svgio; a half with neither
is skipped loudly, and ``OMNIPYTHON_REQUIRE_MICROPYTHON=1`` makes the
MicroPython half's absence a failure.
"""

from pathlib import Path
import ast
import importlib.util
import os
import shutil
import subprocess
import sys
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
FONTS = ROOT / "lib" / "applibs" / "ui" / "controls" / "fonts"
NOWPLAYING = ROOT / "lib" / "applibs" / "ui" / "controls" / "nowplaying.py"
CONTRACT = TESTS / "fonts_contract.py"
NEEDS = "import lvgl, svgio"


def _sizes():
    """``SIZES`` from applibs/ui/controls/fonts/__init__.py, read without importing lvgl."""
    tree = ast.parse((FONTS / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SIZES":
            return ast.literal_eval(node.value)
    raise AssertionError("applibs/ui/controls/fonts/__init__.py has no SIZES")


def _picked():
    """Every size nowplaying's ``_font(...)`` calls name."""
    tree = ast.parse(NOWPLAYING.read_text(encoding="utf-8"))
    sizes = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_font":
            sizes.update(ast.literal_eval(a) for a in node.args)
    return sizes


class FontFilesTest(unittest.TestCase):
    def test_a_font_for_every_size_nowplaying_can_pick(self):
        picked = _picked()
        self.assertTrue(picked)
        for size in picked:
            self.assertIn(size, _sizes())
            self.assertTrue((FONTS / ("latin1_%d.py" % size)).is_file(), size)

    def test_a_font_for_each_size_and_no_other(self):
        found = sorted(int(p.stem.split("_")[1]) for p in FONTS.glob("latin1_*.py"))
        self.assertEqual(tuple(found), _sizes())
        spec = importlib.util.spec_from_file_location("make_fonts", ROOT / "tools" / "make_fonts.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        self.assertEqual(tool.SIZES, _sizes())

    def test_each_holds_an_lvgl_font(self):
        for size in _sizes():
            spec = importlib.util.spec_from_file_location("latin1_%d" % size, FONTS / ("latin1_%d.py" % size))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.assertEqual(mod.DATA[4:8], b"head", size)
            self.assertTrue((FONTS / ("latin1_%d.pyi" % size)).is_file(), size)


def _can_run(interpreter):
    try:
        return subprocess.run([interpreter, "-c", NEEDS], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _micropython():
    candidates = [os.environ.get("OMNIPYTHON_MICROPYTHON"), shutil.which("micropython")]
    candidates += [str(p / "bin" / "micropython") for p in TESTS.parents]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK) and _can_run(c):
            return c
    return None


def _run(interpreter):
    env = dict(os.environ)
    lib = str(ROOT / "lib")
    env["PYTHONPATH"] = os.pathsep.join([lib, str(TESTS), env.get("PYTHONPATH", "")])
    env["MICROPYPATH"] = ":".join([lib, str(TESTS), ".frozen"])
    return subprocess.run([interpreter, str(CONTRACT)], cwd=str(TESTS), env=env,
                          capture_output=True, text=True, timeout=300)


class _Contract:
    interpreter = None
    required = False

    def test_labels_draw_accented_letters(self):
        if self.interpreter is None:
            message = "no interpreter with %r for this half: the font drawing checks did NOT run here" % NEEDS
            if self.required:
                self.fail(message)
            sys.stderr.write("\n*** " + message + " ***\n")
            self.skipTest(message)
        r = _run(self.interpreter)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALL PASSED", r.stdout)


class CPythonTest(_Contract, unittest.TestCase):
    interpreter = sys.executable if _can_run(sys.executable) else None


class MicroPythonTest(_Contract, unittest.TestCase):
    interpreter = _micropython()
    required = os.environ.get("OMNIPYTHON_REQUIRE_MICROPYTHON") == "1"


if __name__ == "__main__":
    unittest.main()
