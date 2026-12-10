# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split: the app on the second screen, and the board's screen as its controller.

In Split (`applibs.app.secondscreen`), an app opens on the TV or second display
as in Cast only, and the board's own screen becomes a control surface for
it, the way a phone becomes a remote. The surface is a trackpad unless the
app shows another: a relative pointer on the big screen, tap to click, two
fingers (or the right edge) to scroll.

Whatever the surface, a text field on the big screen that takes the focus
(one given to `applibs.app.keys.attach`) brings the keyboard up over the board's
screen, and it goes again on Enter or when the field loses the focus.

An app says which surface it wants with ``split`` in its ``app.json``:

- ``"trackpad"``, the default.
- ``"gamepad"``: the Gamepad app's pad. Its d-pad and buttons type arrow
  keys, Enter and Escape into whatever has the focus on the big screen, and
  an app can read the pad itself (`apps.gamepad.split`).
- ``"midi"``: MIDI Controller's pads and knobs, played into the app's MIDI
  in as the input "This board's screen" (`applibs.media.screenmidi`).
- ``"own"``: the app draws its own. Its module has a function
  ``split(scope, surface)``, called once its ``main`` has run, that builds
  on ``surface.room``; whatever it returns is closed with the surface when
  it has a ``close()``.

An app with no ``split`` key that follows MIDI in (``scope.follow("midi.in",
...)``) gets ``"midi"``, and the rest get the trackpad. The gamepad and the
MIDI surface come with their apps, so a board without the Gamepad or MIDI
Controller app shows the trackpad in their place.

An app reaches its controller as ``scope.control``, which is None unless
the app is on a second screen in Split, and can change surface while it
runs::

    def main(scope):
        if scope.control is not None:
            scope.control.show("gamepad")

A surface of your own is a class made with the `Control` it serves, that
builds on ``control.room`` and gives everything back in ``close()``;
`register` lists it under a name for `Control.show`.
"""

import sys

import lvgl as lv

from applibs.app import keys

#: The surfaces the board's screen can be: name -> ``(module, class name)``.
#: A module is imported when its surface is first shown.
SURFACES = {
    "trackpad": ("applibs.ui.trackpad", "Trackpad"),
    "own": ("applibs.ui.split", "Own"),
}
#: The surfaces that come with an app: name -> ``(the app, its module, class
#: name)``, the module inside the app's package.
FROM_APPS = {
    "gamepad": ("gamepad", "split", "Gamepad"),
    "midi": ("midicontroller", "split", "Midi"),
}
#: The surface an app gets when it shows none.
DEFAULT = "trackpad"
#: The surface an app gets when it shows none and follows MIDI in.
MIDI = "midi"
#: The surface an app draws itself.
OWN = "own"


def register(name, module, cls):
    """List a surface of your own under *name*: *module*'s class *cls*."""
    SURFACES[name] = (module, cls)


def _module(name):
    __import__(name)
    return sys.modules[name]


def surface_class(name, launcher=None):
    """The class for surface *name*, imported now. A surface that comes with
    an app (`FROM_APPS`) is found through *launcher*, which knows where the
    app is installed.

    Raises:
        ValueError: no surface has that name, or its app isn't installed.
    """
    if name in SURFACES:
        module, cls = SURFACES[name]
    elif name in FROM_APPS:
        app, inner, cls = FROM_APPS[name]
        package = launcher.module(app) if launcher is not None else None
        if package is None:
            raise ValueError("the %s surface comes with the %s app, which isn't installed" % (name, app))
        module = package + "." + inner
    else:
        names = sorted(list(SURFACES) + list(FROM_APPS))
        raise ValueError("no surface %r: there's %s" % (name, ", ".join(names)))
    return getattr(_module(module), cls)


class Own:
    """The surface an app draws itself (``"split": "own"``): its module's
    ``split(scope, surface)`` builds on `room`.

    Attributes:
        control (Control): the controller it's the surface of.
        room: the LVGL object to build on, on the board's screen.
        display: the second screen's LVGL display, where the app is.

    Raises:
        ValueError: the app's module has no ``split`` function.
    """

    def __init__(self, control):
        self.control = control
        self.room = control.room
        self.display = control.display
        scope = control.scope
        launcher = getattr(scope, "launcher", None)
        package = launcher.module(scope.name) if launcher is not None else None
        build = getattr(_module(package), "split", None) if package else None
        if build is None:
            raise ValueError("%s has no split(scope, surface) to draw its own surface" % (scope.name,))
        self._made = control.apart(lambda: build(scope, self))

    def close(self):
        made, self._made = self._made, None
        close = getattr(made, "close", None)
        if close is not None:
            close()


class Control:
    """What the board's screen is while an app is on the second screen in
    Split: ``scope.control``. The Shell makes it, shows the app's surface,
    and closes it with the app.

    Keys a surface types (`applibs.app.keys.push`) go to LVGL's default focus
    group, which the app's buttons and lists join; the Control makes one
    when there's none.

    Args:
        scope: the app's scope.
        room: the LVGL object on the board's screen that a surface fills.
        display: the second screen's LVGL display, where the app is.
        where (str): what the second screen is called ("Roku: Den").
        name (str): the surface the app asked for (its ``app.json``), or
            None for the one it gets by default.
        later (bool): show nothing until `ready`, as the Shell does while
            the app's ``main`` runs, so an ``own`` surface is drawn once
            the app is built and a default can follow what the app did.
    """

    def __init__(self, scope, room, display, where="", name=None, later=False):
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
        self._asked = name      # what the app asked for, None for the default
        self._midi = False      # the app follows MIDI in
        self._groups = []       # the surface's own focus groups
        if lv.group_get_default() is None:
            lv.group_create().set_default()
        typed = keys.indev()
        if typed.get_group() is None:
            typed.set_group(lv.group_get_default())
        keys.room(room)
        if not later:
            self.ready()

    def ready(self):
        """Show the surface the app gets, if nothing is showing yet: the one
        it asked for, or the default. A surface that can't be shown (its app
        isn't installed, say) is said and the trackpad shown instead."""
        if self.surface is not None:
            return
        name = self._asked or (MIDI if self._midi else DEFAULT)
        try:
            self._show(name)
        except Exception as e:  # noqa: BLE001 - said, and the board's screen still works
            if name == DEFAULT:
                raise
            print("Split: can't show the %s surface: %s; the trackpad instead" % (name, e))
            self._show(DEFAULT)

    def follows_midi(self):
        """The app follows MIDI in (`applibs.app.scope.AppScope.follow` says so):
        an app that asked for no surface gets the MIDI one."""
        self._midi = True
        if self._asked is None and self.name == DEFAULT:
            try:
                self._show(MIDI)
            except Exception as e:  # noqa: BLE001 - the trackpad stays
                print("Split: can't show the %s surface: %s" % (MIDI, e))

    def show(self, name):
        """Make the board's screen the surface *name* (``"trackpad"``),
        closing the one before. Returns the surface.

        Raises:
            ValueError: no surface has that name, or its app isn't installed.
        """
        self._asked = name
        return self._show(name)

    def _show(self, name):
        cls = surface_class(name, getattr(self.scope, "launcher", None))
        if self.surface is not None and self.name == name:
            return self.surface
        self._close_surface()
        try:
            self.surface = cls(self)
        except BaseException:
            self._close_surface()
            raise
        self.name = name
        return self.surface

    def apart(self, build):
        """Call ``build()`` with a focus group of the surface's own as
        LVGL's default, and return what it returns. The buttons a surface
        makes there stay out of the app's group, so the keys it types reach
        the app and not the surface; the group goes with the surface."""
        was = lv.group_get_default()
        group = lv.group_create()
        self._groups.append(group)
        group.set_default()
        try:
            return build()
        finally:
            was.set_default()

    def _close_surface(self):
        surface, self.surface = self.surface, None
        self.name = None
        try:
            if surface is not None:
                surface.close()
        finally:
            try:
                self.room.clean()
            except Exception:  # noqa: BLE001 - the room went with its screen
                pass
            groups, self._groups = self._groups, []
            for group in groups:
                group.delete()

    def close(self):
        """Close the surface, and give the keyboard the bottom of the
        board's screen again. The Shell calls it as the app closes."""
        self._close_surface()
        keys.room(None)
