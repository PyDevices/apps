# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run apps: find them, start them, and hand files between them.

Apps you can switch between, a launcher to run them, and what Home and the
apps it starts share to work together, such as opening a file in the app that
handles it. Install it on its own with ``omip.install("applibs.app")``.

::

    import applibs.app
    applibs.app.run()            # a home screen of every app in ./apps
    applibs.app.run("hello")     # one app, alone
"""

import sys

import multimer

from .foreground import serve
from .launcher import Launcher, host, run_pending_script, run_supervised
from .scope import AppScope


def __getattr__(name):
    if name == "Shell":
        from .shell import Shell

        return Shell
    # MicroPython calls this hook before it tries a package's submodules.
    if sys.implementation.name != "cpython" and name and not name.startswith("__") and "." not in name:
        module = "%s.%s" % (__name__, name)
        try:
            return __import__(module, None, None, (name,))
        except ImportError as exc:
            if str(exc) != "no module named '%s'" % module:
                raise
    raise AttributeError(name)


def run(name=None, folder="apps", *, data_root=None, bar=True):
    """Run the apps in *folder*: a home screen listing them, or app *name* alone.

    Clock is Home on a round or small display when installed. Otherwise
    Home is the app named ``home``, or the list of buttons in ``applibs.app.home``.

    It ends in the main-thread loop, `serve`, and returns the
    ``Launcher`` when the program quits. In a browser, where the page has
    the main thread, it returns the launcher at once. *data_root* moves
    every app's ``data_dir`` and the launcher's restart file (see
    ``applibs.app.data``). The status bar (`applibs.ui.bar`) shows over every app
    that doesn't say otherwise in its ``app.json``; *bar* False leaves it
    off, with a Home button in the corner instead. A plain script the home screen started runs here
    first, before the display opens, and doesn't return.

    On desktop MicroPython, which can't restart itself in place, it runs
    the program again as a child that it starts again on each restart, as a
    board resets: into a script app, and back to the home screen after. It
    ends with the child's exit code.
    """
    run_supervised(name, folder, data_root, bar)
    _windows_app_id()
    if run_pending_script(data_root):
        return None  # a browser, reloading
    from .shell import Shell
    from appdev import lvgl

    app = lvgl.start()  # the one App every LVGL program shares

    launcher = Launcher(app)
    launcher.scan(folder)
    if name is None:
        _use_home(launcher)
    # A window closed while the program starts is read from a timer, and
    # closes the display. The shell is built under a hold, so the quit
    # waits for it to finish, and isn't built at all once the display has
    # gone; `Launcher.switch` does the same for the app.
    with multimer.hold():
        if not app.quit_requested:
            launcher.shell = Shell(launcher, bar=bar)
    launcher.boot(name)
    if host() != "browser":
        serve(app)
    return launcher


#: The identity Windows groups the launcher's windows under on the taskbar.
WINDOWS_APP_ID = "PyDevices.OmniPython.Apps"


def _windows_app_id():
    """On Windows under CPython, give the process an identity of its own, so
    the taskbar shows the window's icon rather than python.exe's. Windows
    reads it when the first window opens, so this runs before the display."""
    if sys.platform != "win32" or sys.implementation.name != "cpython":
        return
    import ctypes  # CPython only, and only here

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)


def _use_home(launcher):
    """Choose the home screen for this display, after scanning the apps."""
    from .shell import fits_home

    if "clock" in launcher.names and not fits_home():
        launcher.home = "clock"
        return
    if "home" not in launcher.names:
        launcher.add("home", "applibs.app.home")
    launcher.home = "home"

# CI scope check, not for merge.
