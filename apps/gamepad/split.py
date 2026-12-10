# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the board's screen a gamepad for the app on the second screen, in Split.

An app whose ``app.json`` says ``"split": "gamepad"`` gets it, or shows it
with ``scope.control.show("gamepad")``. It's the Gamepad app's pad, drawn
on the board's screen, and what it does goes two ways:

- as keys, to whatever has the focus on the big screen: the d-pad and the
  stick are the arrow keys, A and Start are Enter, B and Select are Escape,
  and the shoulders are Previous and Next. A game that reads LVGL's keys
  plays with no change, and so does a list or a menu.
- as a pad an app reads itself, for a game that wants to know what's held:
  ``scope.control.surface.pad`` has the buttons, the hat and the stick
  (`apps.gamepad.pad.Pad`), and ``scope.control.surface.listen(callback)``
  calls ``callback(pad)`` each time one changes.
"""

import lvgl as lv
from applibs.app import keys

from . import controls
from .pad import A, B, L, R, SELECT, START, Pad

#: The keys each button types.
BUTTON_KEYS = {A: "ENTER", START: "ENTER", B: "ESC", SELECT: "ESC", L: "PREV", R: "NEXT"}
#: The hat's directions (0 north, clockwise) that type an arrow; the
#: diagonals type nothing, so a thumb rolling round the d-pad doesn't
#: type both.
HAT_KEYS = {0: "UP", 2: "RIGHT", 4: "DOWN", 6: "LEFT"}
#: How far the stick goes, of 127, before it types an arrow.
STICK_REACH = 80
#: The space over the controls, in pixels.
TOP = 8


def stick_key(x, y):
    """The arrow the stick at *x*, *y* points to, or None near the middle."""
    if max(abs(x), abs(y)) < STICK_REACH:
        return None
    if abs(x) > abs(y):
        return "RIGHT" if x > 0 else "LEFT"
    return "DOWN" if y > 0 else "UP"


class Gamepad:
    """The Gamepad app's pad as Split's surface: `applibs.ui.split` makes it
    with the `applibs.ui.split.Control` it serves.

    Attributes:
        pad (Pad): what's held now.
        typed (list): the last 16 keys it typed, newest last.
    """

    def __init__(self, control):
        self.control = control
        self.pad = Pad()
        self.typed = []
        self._listeners = []
        self._was = (0, None, None)  # buttons, the hat's key, the stick's key
        room = control.room
        room.update_layout()
        W = room.get_width() or lv.display_get_default().get_horizontal_resolution()
        H = room.get_height() or lv.display_get_default().get_vertical_resolution()
        # The pad's own controls stay out of the app's focus group, so the
        # keys it types reach the app and not the pad.
        self.st = control.apart(lambda: controls(control.scope, room, W, H, TOP, self.pad, self._changed))

    def listen(self, callback):
        """Call ``callback(pad)`` each time a button, the hat or the stick changes."""
        self._listeners.append(callback)

    def _type(self, name):
        keys.push(getattr(lv.KEY, name))
        self.typed.append(name)
        del self.typed[:-16]

    def _changed(self):
        pad = self.pad
        buttons, hat_was, stick_was = self._was
        pressed = pad.buttons & ~buttons
        for number, name in BUTTON_KEYS.items():
            if pressed >> number - 1 & 1:
                self._type(name)
        hat = HAT_KEYS.get(pad.hat)
        if hat is None and pad.hat is not None:
            hat = hat_was  # a diagonal keeps the arrow it came from
        if hat is not None and hat != hat_was:
            self._type(hat)
        stick = stick_key(pad.x, pad.y)
        if stick is not None and stick != stick_was:
            self._type(stick)
        self._was = (pad.buttons, hat, stick)
        for callback in self._listeners:
            callback(pad)

    def close(self):
        """Stop following fingers; the controls go with the room they're in."""
        self._listeners = []
        touch = self.st.get("touch")
        if touch is not None:
            touch.clear()
