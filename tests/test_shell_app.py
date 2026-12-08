# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Shell app puts upysh's commands in the REPL's namespace, or says upysh is missing.

The app runs here with LVGL, the display, touchkit's screen and ``os.dupterm``
replaced by stand-ins, and with a stand-in upysh, so what's checked is the
app's own part: which names reach ``__main__``, and that Terminal starts.
On CPython the commands are the app's own ``hostsh``, checked on a real folder.
Terminal needs vtterm, found as ``test_terminal_app`` finds it; without it the
test is skipped, and fails when ``TERMINAL_REQUIRE=1`` is set.
"""

import __main__
import contextlib
import importlib
import io
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from test_terminal_app import ROOT, _Display, _find_vtterm, _Scope


class ShellAppTest(unittest.TestCase):
    def setUp(self):
        paths = _find_vtterm()
        if paths is None:
            if os.environ.get("TERMINAL_REQUIRE"):
                self.fail("no vtterm: set VTTERM_PATH")
            self.skipTest("no vtterm checkout: the Shell app's check did NOT run")
        for p in paths:
            sys.path.insert(0, p)
        self.addCleanup(lambda: [sys.path.remove(p) for p in paths])
        slots = {}

        def dupterm(stream, index=0):
            old = slots.get(index)
            slots[index] = stream
            return old

        self.missing = []
        ui = types.SimpleNamespace(missing=lambda scope, short, text: self.missing.append(short))
        patches = [
            mock.patch.dict(sys.modules, {
                "lvgl": mock.MagicMock(),
                "board_config": types.SimpleNamespace(display_drv=_Display()),
                "touchkit": types.SimpleNamespace(ui=ui),
                "touchkit.ui": ui,
            }),
            mock.patch.object(os, "dupterm", dupterm, create=True),
        ]
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for name in [n for n in sys.modules if n == "vtterm" or n.startswith("vtterm.")]:
            del sys.modules[name]
        for name in ("apps.terminal", "apps.shell"):
            sys.modules.pop(name, None)
        self.shell = importlib.import_module("apps.shell")
        self.shell.CPYTHON = False  # upysh, as on MicroPython
        sys.modules["apps.terminal"].start_all = lambda: ([], [])
        self.slots = slots

    def _upysh(self):
        upysh = types.ModuleType("upysh")
        upysh.ls = object()
        upysh.cat = lambda f: None
        upysh._private = object()
        self.addCleanup(lambda: [delattr(__main__, n) for n in ("ls", "cat") if hasattr(__main__, n)])
        return upysh

    def test_upysh_names_reach_the_prompt_and_terminal_starts(self):
        upysh = self._upysh()
        scope = _Scope()
        with mock.patch.dict(sys.modules, {"upysh": upysh}):
            self.shell.main(scope)
        self.assertIs(__main__.ls, upysh.ls)
        self.assertIs(__main__.cat, upysh.cat)
        self.assertFalse(hasattr(__main__, "_private"), "only upysh's public names, as from upysh import * gives")
        scope.timers[0]()  # Terminal's start: the terminal and the dupterm slot
        self.assertIn(0, self.slots, "Terminal took the dupterm slot")
        self.assertEqual(self.missing, [])

    def test_without_upysh_it_says_so_and_leaves_terminal_alone(self):
        scope = _Scope()
        with mock.patch.dict(sys.modules, {"upysh": None}):
            self.shell.main(scope)
        self.assertEqual(self.missing, ["upysh isn't installed"])
        self.assertEqual(scope.timers, [], "Terminal never started")
        self.assertEqual(self.slots, {})

    def test_cpython_has_the_same_commands_on_its_own_os(self):
        self.shell.CPYTHON = True
        self.addCleanup(lambda: [delattr(__main__, n) for n in self.shell.hostsh.__all__ if hasattr(__main__, n)])
        scope = _Scope()
        with mock.patch.dict(sys.modules, {"upysh": None}):
            self.shell.main(scope)
        self.assertEqual(self.missing, [])
        self.assertIs(__main__.ls, self.shell.hostsh.ls)
        self.assertIs(__main__.cd, os.chdir)
        self.assertFalse(hasattr(__main__, "shutil"), "only the commands reach the prompt")

    def test_cpython_ls_lists_folders_first_and_sizes(self):
        hostsh = importlib.import_module("apps.shell.hostsh")
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "lib"))
            with open(os.path.join(d, "boot.py"), "w") as f:
                f.write("print(1)\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                hostsh.ls(d)
                hostsh.cat(os.path.join(d, "boot.py"))
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "    <dir> lib")
        self.assertEqual(lines[1], "        9 boot.py")
        self.assertIn("k free", out.getvalue())
        self.assertEqual(lines[-1], "print(1)")


if __name__ == "__main__":
    unittest.main()
