# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Start Home when the board starts: the board's main.py, for the apps in /apps.

Put it on the board with
``omip.install("github:PyDevices/apps/apps/home/main.py", target="/")``.

A round screen, or one under 320 pixels wide or 240 tall (a 240 by 320 portrait
one too), opens on Watch instead, where Watch is installed: a watch face, then a wheel of the same
apps. To choose for yourself, set ``HOME`` to ``"home"`` or ``"watch"``.
"""

import appkit

HOME = None  # None: Watch on a round screen or one under 320 by 240, else Home

# A script app Home started runs here, before the display opens. Where timers
# run it in the background, this returns True and Home comes back when it quits.
if not appkit.run_pending_script():
    from display_driver import app
    from appkit.shell import fits_home
    from touchkit import net, shell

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
    appkit.serve()
