# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Start Home when the board starts: the board's main.py, for the apps in /apps.

Put it on the board with
``omip.install("github:PyDevices/apps/apps/home/main.py", target="/")``.

A round screen, or one under 320 pixels wide or 240 tall (a 240 by 320 portrait
one too), opens on Clock when it is installed. Tap the face to open the
app wheel. To choose for yourself, set ``HOME`` to ``"home"`` or ``"clock"``.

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

HOME = None  # None: Clock on a round screen or one under 320 by 240, else Home


def _screenless():
    if applibs.app.host() not in ("board", "circuitpython"):
        return False
    try:
        import board_config
    except ImportError as exc:
        if getattr(exc, "name", None) != "board_config" and str(exc) != "no module named 'board_config'":
            raise
        return True
    return getattr(board_config, "display_drv", None) is None


def _start():
    from applibs.app import wifi as net

    app = None
    headless = _screenless()
    if headless:
        net.boot()
        if not net.ip():
            import multimer
            from applibs.app import foreground

            def joined(_timer):
                if net.ip():
                    foreground.stop()

            # Serve Setup, Improv and the console until the browser display
            # has a station address. Start the display from the main loop.
            timer = multimer.every(1000, joined, name="home.wait_for_wifi")
            try:
                applibs.app.serve()
            finally:
                timer.deinit()
            if not net.ip():
                return
        from appdev import App, load_board_config

        try:
            config = load_board_config()
        except RuntimeError as exc:
            # No remote password, say: the browser display can't open. The
            # board stays up for Setup, Improv and the console instead.
            print("Home: no browser display:", exc)
            applibs.app.serve()
            return
        app = App(config)

    from appdev import lvgl
    from applibs.app import boardshell as shell
    from applibs.app.shell import fits_home

    app = lvgl.start(app)
    shell.quiet_app_timers(app)
    launcher = shell.TouchLauncher(app, home="home")
    launcher.scan("apps")
    if HOME is not None:
        launcher.home = HOME
    elif "clock" in launcher.names and not fits_home():
        launcher.home = "clock"
    elif "home" not in launcher.names:
        launcher.add("home", "applibs.app.home")
    launcher.shell = shell.TouchShell(launcher)
    launcher.boot(launcher.home)
    if not headless:
        # Join a known network and start WebREPL, now the display is up.
        net.boot()
    applibs.app.serve()


# A script app Home started runs here, before the display opens. Where timers
# run it in the background, this returns True and Home comes back when it quits.
if not applibs.app.run_pending_script():
    _start()
