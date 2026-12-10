# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Watch's faces: the hybrid face, then every skin of Clock's analog clock.

A face is made with `make` on a square parent and has ``update_time()``,
which Watch calls a few times a second; it redraws when the second changes.
"""

from applibs.time import localtime
from applibs.time.clockface import AnalogClock
from applibs.time.hybridface import HybridWatch

HYBRID = "OmniPython Hybrid"
DEFAULT = HYBRID


def names():
    """Every face, the default first."""
    return (HYBRID,) + AnalogClock.skin_names()


def make(name, parent, size):
    """Face *name* on *parent*, *size* pixels square. An unknown name
    gets the default face."""
    if name not in AnalogClock.skin_names():
        return HybridWatch(parent, size, localtime.now)
    return AnalogClock(parent, (size, size), localtime.clock_time, name)


def clear_band(size):
    """``(top, bottom)``, in pixels down a face *size* pixels square: the
    band of the default face with no numeral, name or window in it, where a
    line of text can sit."""
    return HybridWatch.clear_band(size)
