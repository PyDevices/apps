# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Which first screen a display gets: Home on 320 by 240 or more, Clock on
anything smaller or round, a 240 by 320 portrait screen included.

    CHOICE_SIZE=170x320 python tests/appkit/home_choice_contract.py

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

from applibs.app import Launcher, _use_home  # noqa: E402

launcher = Launcher(app=object(), apps={"clock": "apps.clock", "home": "apps.home"})
_use_home(launcher)
print(launcher.home)
