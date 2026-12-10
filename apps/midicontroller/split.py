# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play the app on the second screen from the board's screen, in Split: MIDI Controller's pads, knobs and keys.

An app whose ``app.json`` says ``"split": "midi"`` gets it, and so does an
app with no ``split`` key that follows MIDI in. It's MIDI Controller with
every view but Setup, and what it plays goes into the app's MIDI in as the
input "This board's screen" (`applibs.media.screenmidi`), chosen beside the
device's other inputs while it's up. Synth Station plays it as it would a
keyboard on the board's USB port; an app that doesn't read MIDI leaves it
to the board's synth.

It keeps no settings of its own: the channel and the mapping are MIDI
Controller's defaults.
"""

from applibs.media import screenmidi

from . import VIEWS, Controller, links


class _Room:
    """What the controller builds on: the surface's room for its root, and
    its own timers, which stop when the surface closes rather than with
    the app."""

    def __init__(self, scope, room, W, H):
        self.scope = scope
        self.root = room
        self.size = (W, H)
        self.app = getattr(scope, "app", None)
        self.data_dir = None  # nowhere to keep settings: MIDI Controller's defaults
        self._timers = []

    def subscribe(self, device, callback, event_types=None):
        return self.scope.subscribe(device, callback, event_types)

    def every(self, ms, callback):
        tim = self.scope.every(ms, callback)
        self._timers.append(tim)
        return tim

    def after(self, ms, callback):
        tim = self.scope.after(ms, callback)
        self._timers.append(tim)
        return tim

    def on_close(self, fn):
        return fn  # the surface's close does the closing

    def close(self):
        timers, self._timers = self._timers, []
        for tim in timers:
            tim.deinit()


class Midi(Controller):
    """MIDI Controller as Split's surface: `applibs.ui.split` makes it with the
    `applibs.ui.split.Control` it serves.

    Raises:
        ValueError: there's no MIDI here (midiports or endpointkit isn't
            installed), so there's nothing to play into.
    """

    VIEWS = tuple(view for view in VIEWS if view[0] != "setup")

    def __init__(self, control):
        self.control = control
        room = control.room
        room.update_layout()
        self._room = _Room(control.scope, room, room.get_width(), room.get_height())
        self._out = screenmidi.open()
        if self._out is None:
            self._room = None
            raise ValueError("there's no MIDI here to play into")
        info = getattr(getattr(control.scope, "launcher", None), "info", {}).get(control.scope.name) or {}
        self._into = "Playing %s" % (info.get("title") or control.scope.name,)
        try:
            control.apart(lambda: Controller.__init__(self, self._room))
        except BaseException:
            self.close()
            raise

    def choose(self, key, save=True):
        """There's one way out: the app's MIDI in."""
        if self.link is None:
            self.link = links.Link("screen", self._into, self._out)
            self.surface.out = self.link
            self.link_error = None

    def save(self):
        self.surface.changed = False

    def close(self):
        """Stop its timers, let go of what it's playing, and take "This
        board's screen" off MIDI in."""
        room, self._room = self._room, None
        if room is None:
            return
        room.close()
        try:
            if getattr(self, "surface", None) is not None:  # built, or far enough to have a link
                Controller.close(self)
        finally:
            screenmidi.close()
