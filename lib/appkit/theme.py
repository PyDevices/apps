# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""appkit.theme: the device's accent colour, and light or dark.

Both are saved in the data root's ``settings.json``, as ``"accent"`` (one of
`ACCENTS`' names) and ``"light"``, and Settings sets them. The Shell's LVGL
theme and `touchkit.ui`'s palette are made from them, so every app drawn
after a change has the new look::

    from appkit import theme

    theme.accent()            # "Teal" unless another is saved
    theme.set_accent("Blue")
    theme.set_light(True)

The status bar and quick settings keep their own dark look, and an app with
a look of its own (Eye Camera, an instrument's face) keeps it.
"""

import json

from . import data

#: The accents Settings offers: a name and its colour. The first is the default.
ACCENTS = (
    ("Teal", 0x009688),
    ("Blue", 0x2196F3),
    ("Purple", 0x9C27B0),
    ("Pink", 0xE91E63),
    ("Orange", 0xFF9800),
    ("Green", 0x4CAF50),
)

#: The palette in each mode: what `touchkit.ui` names, as RGB integers.
DARK = {
    "BG": 0x0B0E14,     # the screen under every app
    "CARD": 0x121826,   # a card on it: Home's, Settings'
    "PANEL": 0x1A2030,  # a panel, a raised area
    "KEY": 0x2A3550,    # a secondary button
    "LINE": 0x2A3550,   # a card's border, a divider
    "TEXT": 0xFFFFFF,
    "MUTED": 0x9E9E9E,
}
LIGHT = {
    "BG": 0xF2F4F8,
    "CARD": 0xFFFFFF,
    "PANEL": 0xE2E6EE,
    "KEY": 0xC8CFDB,
    "LINE": 0xC8CFDB,
    "TEXT": 0x161A22,
    "MUTED": 0x5E6573,
}

_ACCENT_KEY = "accent"
_LIGHT_KEY = "light"
_listeners = []


def _path():
    return data.join(data.root(), "settings.json")


def _saved():
    try:
        with open(_path(), "rb") as f:
            d = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(key, value, default):
    saved = _saved()
    if value == default:
        saved.pop(key, None)
    else:
        saved[key] = value
    try:
        data.makedirs(data.root())
        with open(_path(), "wb") as f:
            f.write(json.dumps(saved).encode("utf-8"))
    except OSError as e:  # CircuitPython, with CIRCUITPY mounted on a computer
        return "Not saved: %s" % (e,)
    for fn in _listeners:
        fn()
    return None


def accent():
    """The accent's name: the saved one, or the first of `ACCENTS`."""
    name = _saved().get(_ACCENT_KEY)
    for n, _ in ACCENTS:
        if n == name:
            return n
    return ACCENTS[0][0]


def accent_rgb(name=None):
    """The colour of the accent called *name*, or of the device's."""
    name = accent() if name is None else name
    for n, rgb in ACCENTS:
        if n == name:
            return rgb
    raise ValueError("no accent %r: the accents are %s" % (name, ", ".join(n for n, _ in ACCENTS)))


def light():
    """Whether the device is in light mode; dark unless light is saved."""
    return bool(_saved().get(_LIGHT_KEY, False))


def palette():
    """The palette now: `DARK` or `LIGHT`, with ``"ACCENT"`` added."""
    out = dict(LIGHT if light() else DARK)
    out["ACCENT"] = accent_rgb()
    return out


def set_accent(name):
    """Make *name*, one of `ACCENTS`' names, the device's accent.

    Returns:
        str: What to tell the user when it couldn't be saved, else None.
    """
    accent_rgb(name)   # refuses a name that isn't one
    return _save(_ACCENT_KEY, name, ACCENTS[0][0])


def set_light(on):
    """Put the device in light mode, or dark. Returns what `set_accent` does."""
    return _save(_LIGHT_KEY, bool(on), False)


def on_change(fn):
    """Call *fn* after the accent or the mode changes: what the Shell and
    `touchkit.ui` use to take the new look."""
    _listeners.append(fn)
