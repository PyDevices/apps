# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.backlight: how bright the screen is, on a board that can dim it.

A board can dim when its backlight is a PWM output: ``board_config.backlight``
made a PWM, a display driver that made its backlight pin a PWM, or one that
sets brightness by a command to the panel, as an OLED does. A backlight on a
plain pin only goes on and off, and so does a window on a computer: there
`can_dim` is False and Settings shows no slider.

The level is a percentage, saved in the data root's ``settings.json`` as
``"brightness"``. The Shell puts it on the screen when it starts, and `lit`
puts the screen out and back on at that level, not at full.
"""

import json
import sys

from . import data

#: The lowest level a slider offers: a backlight at 0 looks like a dead board.
LOW = 5
FULL = 100
_KEY = "brightness"


def _board():
    return sys.modules.get("board_config")


def _pwm(out):
    return hasattr(out, "duty_u16") or hasattr(out, "duty_cycle")


def can_dim():
    """Whether this board's backlight takes levels between off and full."""
    board = _board()
    out = getattr(board, "backlight", None)
    if out is not None:
        return _pwm(out)
    drv = getattr(board, "display_drv", None)
    if drv is None:
        return False
    try:
        if drv.brightness < 0:  # the driver has nothing to set
            return False
    except (AttributeError, TypeError):
        return False
    if getattr(drv, "_backlight_pin", None) is not None:
        return bool(getattr(drv, "_backlight_is_pwm", False))
    return True  # a command to the panel, or a driver's own brightness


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


def _out(fraction):
    """Put the backlight at *fraction*, 0.0 to 1.0."""
    board = _board()
    out = getattr(board, "backlight", None)
    if out is not None:
        if hasattr(out, "duty_u16"):
            out.duty_u16(int(fraction * 0xFFFF))
        elif hasattr(out, "duty_cycle"):
            out.duty_cycle = int(fraction * 0xFFFF)
        else:
            out.value(1 if fraction > 0 else 0)
        return
    drv = getattr(board, "display_drv", None)
    if drv is not None:
        drv.brightness = fraction


def set_level(pct, save=True):
    """Put the screen at *pct* percent now and, with *save*, from every start after.

    Returns:
        str: What to tell the user when it couldn't be saved, else None.
    """
    pct = min(max(int(pct), LOW), FULL)
    _out(pct / FULL)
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
    return None


def apply():
    """Put the saved level on the screen, where the board can dim. The Shell
    calls it when it starts."""
    if can_dim():
        pct = level()
        if pct != FULL:
            _out(pct / FULL)


def lit(on):
    """Put the screen out, or back on at the saved level."""
    if not on:
        _out(0.0)
    elif can_dim():
        _out(level() / FULL)
    else:
        _out(1.0)
