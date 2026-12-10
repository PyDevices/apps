# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.volume: one volume for everything the board plays.

On a board whose ``audio_out`` Connections routes, every output opened
through it plays at the device's volume, a percentage saved in the data
root's ``settings.json`` as ``"volume"``. An app's own volume still works:
an output at 50 % on a device at 60 % plays at 30 %, and moving the
device's volume moves every output that's open now::

    from applibs.app import volume

    volume.can_set()       # True once the board's audio_out is wrapped
    volume.set_level(40)   # every open output, and every start after

A computer has its own volume, so there `can_set` is False and quick
settings shows no slider.
"""

import json

from . import data

LOW = 0
FULL = 100
_KEY = "volume"

# [output, its app's own level, the set_volume it came with]. An output
# that isn't open yet, or is closed between songs, still takes the level:
# audiodev's outputs keep it and play at it when they open. Its entry goes
# when the app that opened it closes; one opened outside any app, by a
# service at boot, stays.
_open = []
_wrapped = []
_unsaved = None


def _path():
    return data.join(data.root(), "settings.json")


def _saved():
    try:
        with open(_path(), "rb") as f:
            d = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def level():
    """The saved level, `LOW` to `FULL`; `FULL` when none is saved."""
    try:
        pct = int(_saved().get(_KEY, FULL))
    except (TypeError, ValueError):
        return FULL
    return min(max(pct, LOW), FULL)


def can_set():
    """Whether outputs the board opens play at the device's volume."""
    return bool(_wrapped)


def _outputs():
    return _open


def set_level(pct, save=True):
    """Put every output at *pct* percent of its own level now and, with
    *save*, every output after, from every start.

    Returns:
        str: What to tell the user when it couldn't be saved, else None.
    """
    global _unsaved
    pct = min(max(int(pct), LOW), FULL)
    _unsaved = pct   # the level in use until it's saved, or the next start
    for out, own, raw in _outputs():
        raw(own * pct // FULL)
    if not save:
        return None
    saved = _saved()
    if pct == FULL:
        saved.pop(_KEY, None)
    else:
        saved[_KEY] = pct
    try:
        data.makedirs(data.root())
        with open(_path(), "wb") as f:
            f.write(json.dumps(saved).encode("utf-8"))
    except OSError as e:  # CircuitPython, with CIRCUITPY mounted on a computer
        return "Not saved: %s" % (e,)
    _unsaved = None
    return None


def current():
    """The level outputs play at now: the saved one, or one being dragged."""
    return level() if _unsaved is None else _unsaved


class _Master:
    """The board's ``audio_out``, opening each output at the device's volume."""

    def __init__(self, inner):
        self.inner = inner
        self.capability = getattr(inner, "capability", None)

    def __call__(self, *args, **kwargs):
        out = self.inner(*args, **kwargs)
        track(out)
        return out

    def __repr__(self):
        return "MasterVolume(%r)" % (self.inner,)


def track(out):
    """Play *out* at the device's volume from now on; returns *out*.

    Its own ``set_volume`` keeps working, as a share of the device's.
    """
    raw = getattr(out, "set_volume", None)
    if raw is None:
        return out
    for e in _outputs():
        if e[0] is out:
            return out   # through two wraps: scaled once
    entry = [out, int(getattr(out, "volume", FULL)), raw]

    def set_volume(percent):
        entry[1] = min(max(int(percent), 0), FULL)
        raw(entry[1] * current() // FULL)
        return entry[1]

    try:
        out.set_volume = set_volume
    except AttributeError:
        pass   # a native output: the device's level, without its own
    _outputs().append(entry)
    _owned_by_app(entry)
    if current() != FULL:   # at full it plays as opened: no call to its codec
        raw(entry[1] * current() // FULL)
    return out


def _owned_by_app(entry):
    from . import scope

    scopes = scope.open_scopes()
    if scopes:   # the newest is the app running now
        scopes[-1].on_close(lambda: _forget(entry))


def _forget(entry):
    _open[:] = [e for e in _open if e is not entry]


def install(peripherals):
    """Wrap *peripherals*' ``audio_out`` so what it opens plays at the
    device's volume. Connections calls it once it routes the board's audio;
    again, it does nothing."""
    own = getattr(peripherals, "audio_out", None)
    if own is None or isinstance(own, _Master):
        return
    import boarddev

    boarddev.replace_role(peripherals, "audio_out", _Master(own))
    _wrapped.append(peripherals)


def reset():
    """Forget the outputs, the wrap and a level not yet saved, for a check
    that starts over."""
    global _unsaved
    del _open[:]
    del _wrapped[:]
    _unsaved = None
