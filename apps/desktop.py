# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Start Home on a computer, or add it to the Windows Start menu.

pip installs two commands that run this: ``omnipython-apps``, which opens
Home with no terminal window on Windows, and ``omnipython-apps-terminal``,
which keeps the terminal so you can read what the apps print::

    omnipython-apps                     # Home
    omnipython-apps chess               # one app on its own
    omnipython-apps --add-shortcut      # a Start menu entry for Home (Windows)
    omnipython-apps --remove-shortcut   # and take it away again
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import sysconfig
import traceback
from pathlib import Path

#: The command the shortcut starts: the one with no terminal window.
GUI_COMMAND = "omnipython-apps"
SHORTCUT_NAME = "OmniPython Apps.lnk"
ICON = Path(__file__).with_name("omnipython-apps.ico")
#: The taskbar identity applibs.app.run gives Home (applibs.app.WINDOWS_APP_ID). The
#: shortcut carries it too, so a pinned shortcut and the running Home share
#: one taskbar button.
APP_ID = "PyDevices.OmniPython.Apps"

# WScript.Shell writes the shortcut, then the shell's own property store gives
# it the AppUserModelID, which WScript.Shell can't set. The paths and the ID
# come in through the environment, so no quoting can break the script.
_WRITE_SHORTCUT = """
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SHORTCUT_PATH)
$s.TargetPath = $env:SHORTCUT_TARGET
$s.WorkingDirectory = $env:SHORTCUT_DIR
$s.IconLocation = $env:SHORTCUT_ICON + ',0'
$s.Description = 'Every app for Home'
$s.Save()
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct PropertyKey { public Guid FormatId; public uint PropertyId; }

[StructLayout(LayoutKind.Explicit, Size = 24)]
public struct PropVariant { [FieldOffset(0)] public ushort Type; [FieldOffset(8)] public IntPtr Value; }

[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IPropertyStore {
    void GetCount(out uint count);
    void GetAt(uint index, out PropertyKey key);
    void GetValue(ref PropertyKey key, out PropVariant value);
    void SetValue(ref PropertyKey key, ref PropVariant value);
    void Commit();
}

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
public class ShellLink { }

public static class ShortcutAppId {
    public static void Set(string path, string id) {
        var link = new ShellLink();
        ((IPersistFile)link).Load(path, 2);  // STGM_READWRITE
        var key = new PropertyKey { FormatId = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), PropertyId = 5 };
        var value = new PropVariant { Type = 31, Value = Marshal.StringToCoTaskMemUni(id) };  // VT_LPWSTR
        try {
            var store = (IPropertyStore)link;
            store.SetValue(ref key, ref value);
            store.Commit();
            ((IPersistFile)link).Save(path, true);
        } finally {
            Marshal.FreeCoTaskMem(value.Value);
        }
    }
}
'@
[ShortcutAppId]::Set($env:SHORTCUT_PATH, $env:SHORTCUT_APP_ID)
"""


def start_menu() -> Path:
    """The current user's Start menu Programs folder."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise SystemExit("APPDATA isn't set, so there's no Start menu folder to put the shortcut in")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def gui_launcher() -> Path:
    """The ``omnipython-apps.exe`` that pip installed beside this command."""
    folders = [Path(sys.argv[0]).resolve().parent, Path(sysconfig.get_path("scripts"))]
    try:
        folders.append(Path(sysconfig.get_path("scripts", f"{os.name}_user")))
    except KeyError:
        pass
    for folder in folders:
        exe = folder / f"{GUI_COMMAND}.exe"
        if exe.is_file():
            return exe
    raise SystemExit(
        f"can't find {GUI_COMMAND}.exe in {', '.join(str(f) for f in folders)}: "
        "reinstall omnipython-apps with pip, then try again"
    )


def _windows_only(option: str) -> None:
    if sys.platform != "win32":
        raise SystemExit(f"{option} makes a Windows Start menu shortcut; elsewhere, start Home with {GUI_COMMAND}")


def add_shortcut() -> Path:
    """Write a Start menu shortcut that opens Home with its own icon.

    pip's ``omnipython-apps.exe`` can't carry an icon of its own, so the
    shortcut gives it one, and Home's AppUserModelID, so pinning it puts Home
    on the taskbar as one button. Returns the shortcut's path.
    """
    _windows_only("--add-shortcut")
    shortcut = start_menu() / SHORTCUT_NAME
    env = dict(os.environ)
    env.update(
        SHORTCUT_PATH=str(shortcut),
        SHORTCUT_TARGET=str(gui_launcher()),
        SHORTCUT_DIR=str(Path.home()),
        SHORTCUT_ICON=str(ICON),
        SHORTCUT_APP_ID=APP_ID,
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WRITE_SHORTCUT],
        env=env,
        check=True,
    )
    if not shortcut.is_file():
        raise SystemExit(f"PowerShell ran but {shortcut} isn't there")
    return shortcut


def remove_shortcut() -> Path:
    """Remove the Start menu shortcut `add_shortcut` wrote. Returns its path."""
    _windows_only("--remove-shortcut")
    shortcut = start_menu() / SHORTCUT_NAME
    shortcut.unlink(missing_ok=True)
    return shortcut


def no_terminal() -> bool:
    """True under Windows' ``omnipython-apps``, which runs with no terminal to print to."""
    return sys.platform == "win32" and sys.stderr is None


def show_error(text: str) -> None:
    """Show *text* in a Windows message box, the one place a run with no terminal can report."""
    import ctypes

    mb_iconerror = 0x10
    mb_setforeground = 0x10000
    ctypes.windll.user32.MessageBoxW(None, text, "OmniPython Apps", mb_iconerror | mb_setforeground)


def main(argv: list[str] | None = None) -> int:
    """Run Home, or one app, or add or remove the Start menu shortcut.

    With no terminal to print to, an error that stops it is shown in a message
    box, rather than lost with the window that never opened.
    """
    if not no_terminal():
        return _main(argv)
    try:
        return _main(argv)
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            raise
        show_error(str(exc.code))
        return 1
    except Exception as exc:
        # The error itself first: the traceback under it can run long.
        error = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        show_error(f"Home couldn't start:\n\n{error}\n\n{traceback.format_exc()}")
        return 1


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog=GUI_COMMAND, description="Start Home, with every app installed.")
    parser.add_argument("app", nargs="?", help="run this app on its own, without Home")
    shortcut = parser.add_mutually_exclusive_group()
    shortcut.add_argument("--add-shortcut", action="store_true", help="add Home to the Windows Start menu")
    shortcut.add_argument("--remove-shortcut", action="store_true", help="remove it from the Start menu")
    args = parser.parse_args(argv)
    if args.add_shortcut:
        print(f"added {add_shortcut()}")
        return 0
    if args.remove_shortcut:
        print(f"removed {remove_shortcut()}")
        return 0

    import applibs.app

    # The apps installed with this command, wherever it's started: applibs.app.run's
    # own default, "apps", is read from the current folder.
    applibs.app.run(args.app, folder=str(Path(__file__).resolve().parent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
