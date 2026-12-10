# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Start Home when the board starts: the board's main.py, for the apps in /apps.

Put it on the board with
``omip.install("github:PyDevices/apps/apps/home/main.py", target="/")``.

A round screen, or one under 320 pixels wide or 240 tall (a 240 by 320 portrait
one too), opens on Watch instead, where Watch is installed: a watch face, then a wheel of the same
apps. To choose for yourself, set ``HOME`` to ``"home"`` or ``"watch"``.

A reset in the middle of an update can leave a set of packages half swapped.
omip finishes the swap when it's imported, so where its note is left, omip is
imported before anything it installed.
"""

import os
import sys


def _swap_left():
    """Whether omip left a note of a swap a reset stopped, in a library folder on the path."""
    for folder in sys.path:
        if isinstance(folder, str) and folder != ".frozen":
            try:
                os.stat(folder.rstrip("/") + "/.omip-swap")
                return True
            except OSError:
                pass
    return False


if _swap_left():
    import omip  # noqa: F401  Importing it finishes the swap.

import applibs.app

HOME = None  # None: Watch on a round screen or one under 320 by 240, else Home

# A script app Home started runs here, before the display opens. Where timers
# run it in the background, this returns True and Home comes back when it quits.
if not applibs.app.run_pending_script():
    from appdev import lvgl
    app = lvgl.start()
    from applibs.app.shell import fits_home
    from applibs.app import wifi as net, boardshell as shell

    shell.quiet_app_timers(app)
    launcher = shell.TouchLauncher(app, home="home")
    launcher.scan("apps")
    if HOME is not None:
        launcher.home = HOME
    elif "watch" in launcher.names and not fits_home():
        launcher.home = "watch"
    launcher.shell = shell.TouchShell(launcher)
    launcher.boot(launcher.home)
    # Join a known network and start WebREPL, now the display is up.
    net.boot()
    applibs.app.serve()
