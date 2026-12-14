# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Which first screen a display gets: Home on 320 by 240 or more, Clock on
anything smaller or round, a 240 by 320 portrait screen included.

    CHOICE_SIZE=170x320 python tests/appkit/home_choice_contract.py

``CHOICE_BOARD_LAUNCHER=1`` boots and switches the boards' own launcher instead.
``CHOICE_ROUND=1`` makes the display a round panel. It prints ``home`` or
``clock`` and exits 0, or 2 if something it needs isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


_HERE = _up(__file__)
_ROOT = _up(_up(_HERE))
sys.path[:0] = [_ROOT + "/lib", _HERE, _up(_HERE)]

try:
    import lvgl  # noqa: F401
except ImportError as e:
    print("can't run the Home choice:", e)
    sys.exit(2)

import _headless  # noqa: E402

W, H = (int(n) for n in os.getenv("CHOICE_SIZE", "320x240").split("x"))
ROUND = os.getenv("CHOICE_ROUND") == "1"


class _Board:
    display_drv = type("drv", (), {"round": ROUND, "width": W, "height": H})()


sys.modules["board_config"] = _Board()
_headless.display(W, H)

from applibs.app import Launcher, _use_home, data  # noqa: E402
from applibs.app.shell import fits_home  # noqa: E402

HOME = None


def old_main_choice(launcher):
    # The choice in the board's original main.py.
    if HOME is not None:
        launcher.home = HOME
    elif "watch" in launcher.names and not fits_home():
        launcher.home = "watch"


class _BootProbe(Launcher):
    def switch(self, name, *, at=None):
        self.current = name


legacy = os.getenv("CHOICE_LEGACY")
if legacy:
    folder = data.join(os.getenv("APPKIT_TEST_DIR"), "apps")
    names = ("home", "clock", "watch") if legacy == "leftover" else ("home", "clock")
    for name in names:
        location = data.makedirs(data.join(folder, name))
        with open(data.join(location, "app.json"), "w") as manifest:
            manifest.write("{}")
    launcher = _BootProbe(app=object(), home="home")
    launcher.scan(folder)
    old_main_choice(launcher)
    launcher.boot(launcher.home)
    assert "watch" not in tuple(launcher.names), "Watch was listed"
    print(launcher.current)
elif os.getenv("CHOICE_BOARD_LAUNCHER"):
    # The launcher a board's main.py makes: it boots, and an app's old name
    # still opens the app that took it in at the right place.
    import multimer  # noqa: E402
    from appdev import App  # noqa: E402
    from applibs.app import boardshell  # noqa: E402

    launcher = boardshell.TouchLauncher(
        App.current() or App(), {"home": "sample_apps.counter", "link": "sample_apps.clock"}, home="home"
    )
    launcher.boot()
    assert launcher.current == "home" and launcher.scope.at is None
    launcher.switch("medialink_doorbell")
    assert (launcher.current, launcher.scope.at) == ("link", "doorbell"), launcher.scope.at
    launcher.switch("link", at="baby_monitor")
    assert launcher.scope.at == "baby_monitor", launcher.scope.at
    assert [entry[0] for entry in launcher.history] == ["home", "medialink_doorbell", "link"], launcher.history
    print(launcher.current)
    launcher.stop()
    App.current()._perform_teardown()
    multimer.stop_all()
    multimer.keepalive(False)
else:
    launcher = Launcher(app=object(), apps={"clock": "apps.clock", "home": "apps.home"})
    _use_home(launcher)
    print(launcher.home)
