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
from pathlib import Path

#: The command the shortcut starts: the one with no terminal window.
GUI_COMMAND = "omnipython-apps"
SHORTCUT_NAME = "OmniPython Apps.lnk"
ICON = Path(__file__).with_name("omnipython-apps.ico")

# WScript.Shell writes the shortcut; the paths come in through the environment,
# so no quoting can break the script.
_WRITE_SHORTCUT = """
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SHORTCUT_PATH)
$s.TargetPath = $env:SHORTCUT_TARGET
$s.WorkingDirectory = $env:SHORTCUT_DIR
$s.IconLocation = $env:SHORTCUT_ICON + ',0'
$s.Description = 'Every app for Home'
$s.Save()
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
    shortcut gives it one. Returns the shortcut's path.
    """
    _windows_only("--add-shortcut")
    shortcut = start_menu() / SHORTCUT_NAME
    env = dict(os.environ)
    env.update(
        SHORTCUT_PATH=str(shortcut),
        SHORTCUT_TARGET=str(gui_launcher()),
        SHORTCUT_DIR=str(Path.home()),
        SHORTCUT_ICON=str(ICON),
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


def main(argv: list[str] | None = None) -> int:
    """Run Home, or one app, or add or remove the Start menu shortcut."""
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

    import appkit

    appkit.run(args.app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
