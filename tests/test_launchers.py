# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The commands omnipython-apps installs: ``omnipython-apps`` and
``omnipython-apps-terminal`` start Home, ``--add-shortcut`` writes a Windows
Start menu shortcut with Home's icon, and on Windows applibs.app.run gives the
process its own taskbar identity before the display opens.

    python -m unittest tests.test_launchers

Windows itself isn't needed: these stand in for PowerShell and for ctypes.
"""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


desktop = _load("apps_desktop", ROOT / "apps" / "desktop.py")


class ShortcutTest(unittest.TestCase):
    def test_add_shortcut_elsewhere_says_it_is_for_windows(self):
        with mock.patch.object(sys, "platform", "linux"):
            with self.assertRaises(SystemExit) as caught:
                desktop.main(["--add-shortcut"])
        self.assertIn("Windows Start menu", str(caught.exception))

    def test_add_shortcut_points_at_the_gui_launcher_with_the_icon(self):
        self.assertTrue(desktop.ICON.is_file(), "the .ico ships beside apps/desktop.py")
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "Scripts"
            scripts.mkdir()
            (scripts / "omnipython-apps.exe").write_bytes(b"")
            seen = {}

            def powershell(cmd, env, check):
                seen.update(cmd=cmd, env=env)
                Path(env["SHORTCUT_PATH"]).parent.mkdir(parents=True)
                Path(env["SHORTCUT_PATH"]).write_bytes(b"lnk")

            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
                sys, "argv", [str(scripts / "omnipython-apps")]
            ), mock.patch.dict(os.environ, {"APPDATA": tmp}), mock.patch.object(
                desktop.subprocess, "run", powershell
            ), mock.patch.object(desktop.sysconfig, "get_path", lambda *a: tmp):
                # sysconfig itself can't be asked about Windows from elsewhere.
                shortcut = desktop.add_shortcut()
                self.assertTrue(shortcut.is_file())
                self.assertEqual(shortcut.name, "OmniPython Apps.lnk")
                self.assertEqual(seen["cmd"][0], "powershell.exe")
                self.assertEqual(seen["env"]["SHORTCUT_TARGET"], str(scripts / "omnipython-apps.exe"))
                self.assertEqual(seen["env"]["SHORTCUT_ICON"], str(desktop.ICON))
                self.assertEqual(seen["env"]["SHORTCUT_APP_ID"], "PyDevices.OmniPython.Apps")
                self.assertIn("SHORTCUT_APP_ID", seen["cmd"][-1])
                desktop.remove_shortcut()
                self.assertFalse(shortcut.exists())

    def test_no_gui_launcher_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            sys, "argv", [os.path.join(tmp, "nothing")]
        ), mock.patch.object(desktop.sysconfig, "get_path", lambda *a: tmp):
            with self.assertRaises(SystemExit) as caught:
                desktop.gui_launcher()
        self.assertIn("omnipython-apps.exe", str(caught.exception))


class PyprojectTest(unittest.TestCase):
    def test_pyproject_installs_both_commands_and_the_icon(self):
        text = (ROOT / "apps" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.gui-scripts]\n"omnipython-apps" = "apps.desktop:main"', text)
        self.assertIn('[project.scripts]\n"omnipython-apps-terminal" = "apps.desktop:main"', text)
        self.assertIn('"apps" = ["omnipython-apps.ico"]', text)


class AppIdTest(unittest.TestCase):
    def _appkit(self, pending):
        # By its file, with its submodules stood in: the real ones bring LVGL.
        stubs = {
            "applibs.app.foreground": types.SimpleNamespace(serve=None),
            "applibs.app.launcher": types.SimpleNamespace(
                Launcher=None, host=None, run_pending_script=lambda data_root: pending,
                run_supervised=lambda *args: False,
            ),
            "applibs.app.scope": types.SimpleNamespace(AppScope=None),
            "applibs.app.shell": types.SimpleNamespace(Shell=None, fits_home=None),
        }
        spec = importlib.util.spec_from_file_location(
            "applibs.app", ROOT / "lib" / "applibs" / "app" / "__init__.py", submodule_search_locations=[]
        )
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {**stubs, "applibs.app": module}):
            spec.loader.exec_module(module)
        return module

    def _fake_ctypes(self, ids):
        shell32 = types.SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=ids.append)
        return types.SimpleNamespace(windll=types.SimpleNamespace(shell32=shell32))

    def test_run_sets_the_id_on_windows_before_anything_else(self):
        appmod = self._appkit(pending=True)  # a pending script: run returns before the display
        ids = []
        with mock.patch.object(sys, "platform", "win32"), mock.patch.dict(sys.modules, {"ctypes": self._fake_ctypes(ids)}):
            self.assertIsNone(appmod.run())
        self.assertEqual(ids, ["PyDevices.OmniPython.Apps"])

    def test_shortcut_carries_the_same_id(self):
        # One taskbar button for a pinned shortcut and the running Home.
        self.assertEqual(desktop.APP_ID, self._appkit(pending=True).WINDOWS_APP_ID)

    def test_run_leaves_other_systems_alone(self):
        appmod = self._appkit(pending=True)
        ids = []
        with mock.patch.object(sys, "platform", "linux"), mock.patch.dict(sys.modules, {"ctypes": self._fake_ctypes(ids)}):
            appmod.run()
        self.assertEqual(ids, [])


class NoTerminalErrorTest(unittest.TestCase):
    """``omnipython-apps`` on Windows has no terminal, so an error that stops
    Home goes to a message box rather than nowhere."""

    def _run(self, platform, stderr, appkit_run):
        shown = []
        appmod = types.SimpleNamespace(run=appkit_run)
        with mock.patch.object(sys, "platform", platform), mock.patch.object(
            sys, "stderr", stderr
        ), mock.patch.dict(sys.modules, {"applibs": types.SimpleNamespace(app=appmod), "applibs.app": appmod}), mock.patch.object(desktop, "show_error", shown.append):
            code = desktop.main([])
        return code, shown

    def test_a_startup_error_is_shown_with_its_traceback(self):
        def run(app, folder=None):
            raise FileNotFoundError("Could not find module 'SDL2.dll'")

        code, shown = self._run("win32", None, run)
        self.assertEqual(code, 1)
        self.assertEqual(len(shown), 1)
        self.assertTrue(shown[0].startswith("Home couldn't start:\n\nFileNotFoundError: Could not find"), shown[0])
        self.assertIn("Traceback", shown[0])
        self.assertIn("SDL2.dll", shown[0])

    def test_a_message_exit_is_shown(self):
        def run(app, folder=None):
            raise SystemExit("can't find omnipython-apps.exe")

        code, shown = self._run("win32", None, run)
        self.assertEqual((code, shown), (1, ["can't find omnipython-apps.exe"]))

    def test_with_a_terminal_the_error_is_raised_as_usual(self):
        def run(app, folder=None):
            raise RuntimeError("boom")

        with self.assertRaisesRegex(RuntimeError, "boom"):
            self._run("win32", sys.__stderr__, run)

    def test_a_clean_run_shows_nothing(self):
        code, shown = self._run("win32", None, lambda app, folder=None: None)
        self.assertEqual((code, shown), (0, []))



class InstalledAppsTest(unittest.TestCase):
    """The commands run the apps installed with them, even from a folder that
    holds a folder named apps (a checkout of this repository, say)."""

    def test_home_reads_the_installed_apps_not_the_current_folder(self):
        seen = {}

        def run(app, folder="apps"):
            seen.update(app=app, folder=folder)

        appmod = types.SimpleNamespace(run=run)
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "apps" / "docs").mkdir(parents=True)
            os.chdir(tmp)
            try:
                with mock.patch.dict(sys.modules, {"applibs": types.SimpleNamespace(app=appmod), "applibs.app": appmod}):
                    self.assertEqual(desktop.main([]), 0)
            finally:
                os.chdir(here)
        self.assertEqual(Path(seen["folder"]), (ROOT / "apps").resolve())
        self.assertTrue(Path(seen["folder"]).is_absolute(), seen["folder"])

if __name__ == "__main__":
    unittest.main()
