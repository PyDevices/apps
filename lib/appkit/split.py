# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split: the app on the second screen, and the board's screen as its controller.

In Split (`appkit.secondscreen`), an app opens on the TV or second display
as in Cast only, and the board's own screen becomes a control surface for
it, the way a phone becomes a remote. The surface is a trackpad unless the
app shows another: a relative pointer on the big screen, tap to click, two
fingers (or the right edge) to scroll.

Whatever the surface, a text field on the big screen that takes the focus
(one given to `appkit.keys.attach`) brings the keyboard up over the board's
screen, and it goes again on Enter or when the field loses the focus.

An app reaches its controller as ``scope.control``, which is None unless
the app is on a second screen in Split::

    def main(scope):
        if scope.control is not None:
            scope.control.show("trackpad")

A surface of your own is a class made with the `Control` it serves, that
builds on ``control.room`` and gives everything back in ``close()``;
`register` lists it under a name for `Control.show`.
"""

import sys

from . import keys

#: The surfaces the board's screen can be: name -> ``(module, class name)``.
#: A module is imported when its surface is first shown.
SURFACES = {
    "trackpad": ("appkit.trackpad", "Trackpad"),
}
#: The surface an app gets when it shows none.
DEFAULT = "trackpad"


def register(name, module, cls):
    """List a surface of your own under *name*: *module*'s class *cls*."""
    SURFACES[name] = (module, cls)


def surface_class(name):
    """The class for surface *name*, imported now.

    Raises:
        ValueError: no surface has that name.
    """
    try:
        module, cls = SURFACES[name]
    except KeyError:
        raise ValueError("no surface %r: there's %s" % (name, ", ".join(sorted(SURFACES))))
    __import__(module)
    return getattr(sys.modules[module], cls)


class Control:
    """What the board's screen is while an app is on the second screen in
    Split: ``scope.control``. The Shell makes it, shows the app's surface,
    and closes it with the app.

    Args:
        scope: the app's scope.
        room: the LVGL object on the board's screen that a surface fills.
        display: the second screen's LVGL display, where the app is.
        where (str): what the second screen is called ("Roku: Den").
        name (str): the surface to show first; `DEFAULT` when None.
    """

    def __init__(self, scope, room, display, where="", name=None):
        self.scope = scope
        #: The LVGL object a surface builds on, on the board's screen.
        self.room = room
        #: The second screen's LVGL display.
        self.display = display
        #: What the second screen is called.
        self.where = where
        #: The surface showing now, and its name.
        self.surface = None
        self.name = None
        keys.room(room)
        self.show(name or DEFAULT)

    def show(self, name):
        """Make the board's screen the surface *name* (``"trackpad"``),
        closing the one before. Returns the surface.

        Raises:
            ValueError: no surface has that name.
        """
        cls = surface_class(name)
        if self.surface is not None and self.name == name:
            return self.surface
        self._close_surface()
        self.surface = cls(self)
        self.name = name
        return self.surface

    def _close_surface(self):
        surface, self.surface = self.surface, None
        self.name = None
        if surface is not None:
            surface.close()
        try:
            self.room.clean()
        except Exception:  # noqa: BLE001 - the room went with its screen
            pass

    def close(self):
        """Close the surface, and give the keyboard the bottom of the
        board's screen again. The Shell calls it as the app closes."""
        self._close_surface()
        keys.room(None)
