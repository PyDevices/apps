# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Start Eye Camera when the board starts, full screen, as the ESP32-P4X-EYE does.

Install the app with ``omip.install("github:PyDevices/apps/apps/eyecam")``,
then put this file at the board's root as its main.py with
``omip.install("github:PyDevices/apps/apps/eyecam/main.py", target="/")``.
Home's main.py, installed the same way, takes the board back to Home.
On a desktop, run it from this folder (see the README).

The board joins a Wi-Fi network it knows (from ``settings.toml`` or one it
remembered) and starts WebREPL once Camera is on the screen, as Home does. With
none to join, Eye Camera runs offline, keeps trying in the background and
offers Wi-Fi setup over Bluetooth.
"""

import applibs.app

# A script app Home started runs here, before the display opens.
if not applibs.app.run_pending_script():
    from appdev import lvgl
    app = lvgl.start()

    launcher = applibs.app.Launcher(app)
    launcher.scan("apps")
    launcher.shell = applibs.app.Shell(launcher)
    launcher.boot("eyecam")
    from applibs.app import wifi as net

    # Join a known network and start WebREPL, now Eye Camera is up.
    net.boot()
    if applibs.app.host() != "browser":
        applibs.app.serve(app)
