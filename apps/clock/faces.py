# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw Clock's nine faces and keep the chosen one across restarts."""

import errno
import json

from applibs.app import data
from applibs.time import localtime
from applibs.time.clockface import AnalogClock
from applibs.time.hybridface import HybridWatch

HYBRID = "OmniPython Hybrid"
DEFAULT = HYBRID
APP_DEFAULT = "Grand Classic"


def names():
    """Every face, in swipe order."""
    return (HYBRID,) + AnalogClock.skin_names()


def make(name, parent, size):
    """Draw an analog face across *size*, or a hybrid in its square parent."""
    if name == HYBRID:
        return HybridWatch(parent, min(size), localtime.now)
    return AnalogClock(parent, size, localtime.clock_time, name)


def clear_band(size):
    """The top and bottom of the space for a caption on the hybrid face."""
    return HybridWatch.clear_band(size)


def _read(path):
    with open(path) as f:
        value = json.load(f)
    name = value.get("face") if isinstance(value, dict) else None
    return name if name in names() else None


def load(scope, default):
    """Read Clock's choice, importing a saved Watch face on first use."""
    try:
        return _read(data.join(scope.data_dir, "face.json")) or default
    except ValueError:
        return default
    except OSError as exc:
        if not exc.args or exc.args[0] != errno.ENOENT:
            return default
    try:
        name = _read(data.join(data.root(), "watch", "face.json"))
    except (OSError, ValueError):
        return default
    if name is not None:
        save(scope, name)
    return name or default


def save(scope, name):
    """Keep *name* in Clock's data folder."""
    try:
        with open(data.join(scope.data_dir, "face.json"), "w") as f:
            json.dump({"face": name}, f)
    except OSError as exc:
        print("clock: the face wasn't saved: %r" % (exc,))
