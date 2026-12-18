# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The rig: the engine, the one effect in it, the MIDI switch and what the app
remembers between runs.

Everything here runs without a screen. The app's screen calls these methods,
and so do the tests. The effect, its patch and its knobs are kept in a JSON
file (`save`), and the MIDI switch in another, which `footswitch.Switches`
writes when a switch is learned.
"""

import json

from . import CHANNELS, effects, footswitch
from .engine import Engine

#: The share of real time a board can spend on the effect before the sound
#: arrives in fragments.
KEEPS_UP = 0.9

#: How long a knob rests before its value is written to the file.
SETTLE_MS = 1500


class TooMuch(ValueError):
    """The effect would take more of real time than this board has."""


class Rig:
    """The effect in the signal path, with a bypass switch.

    Args:
        output: where it plays, as `outputs.DefaultOutput` is.
        settings: the path of the file that keeps the effect and its knobs,
            or None not to keep them.
        midi: the path of the file that keeps the learned MIDI switch, or
            None.
        channels: the channels the input brings.
        enforce: refuse an effect that would take more than `KEEPS_UP` of
            real time, as a board has to.
        on_bypass: ``on_bypass(bypassed)`` when the switch is pressed on
            the MIDI controller.
        on_learn: as `footswitch.Switches` calls it.
    """

    def __init__(self, output, settings=None, midi=None, channels=CHANNELS,
                 enforce=False, on_bypass=None, on_learn=None):
        self.engine = Engine(output, channels)
        self.settings = settings
        self.enforce = enforce
        self.on_bypass = on_bypass
        self.note = None
        self.switches = footswitch.Switches(
            on_press=self._pressed, on_learn=on_learn, path=midi)
        self.midi_ports = []
        self._dirty = None

    @property
    def pedal(self):
        return self.engine.pedal

    @property
    def bypassed(self):
        return self.engine.bypassed

    # -- the effect --------------------------------------------------------

    def _measure(self, name):
        try:
            return effects.measure(name, channels=self.engine.channels())
        except (OSError, ValueError, MemoryError, RuntimeError) as e:
            print("couldn't measure %s: %r" % (name, e))
            return None

    def choose(self, name):
        """Put effect *name* in the chain, from its first patch. Raises
        `TooMuch` where the board can't keep up with it, and leaves what was
        there alone."""
        pedal = effects.Pedal(name)
        self._put(pedal)
        self.touch()
        return pedal

    def _put(self, pedal):
        pedal.load = self._measure(pedal.name)
        if self.enforce and pedal.load is not None and pedal.load > KEEPS_UP:
            raise TooMuch("%s would take %d%% of real time: too much here"
                          % (pedal.title, int(pedal.load * 100)))
        self.engine.set_pedal(pedal)

    def turn(self, key, value):
        """Move knob *key* to *value*, 0 to 127."""
        if self.pedal is not None:
            self.pedal.set(key, value)
            self.touch()

    def set_patch(self, index):
        if self.pedal is not None:
            self.pedal.set_patch(index)
            self.touch()

    # -- bypass ------------------------------------------------------------

    def set_bypass(self, bypassed):
        self.engine.set_bypass(bypassed)

    def toggle_bypass(self):
        """The footswitch: the effect out of the signal path, or back in."""
        self.engine.set_bypass(not self.engine.bypassed)
        return self.engine.bypassed

    def _pressed(self, slot):
        bypassed = self.toggle_bypass()
        if self.on_bypass is not None:
            self.on_bypass(bypassed)

    # -- what is kept ------------------------------------------------------

    def start(self, first):
        """The effect kept last time, or *first*. A file that is missing,
        unreadable or names an effect this build doesn't carry is passed
        over."""
        pedal = None
        state = self._read()
        if state is not None:
            try:
                pedal = effects.Pedal.from_state(state)
            except (AttributeError, KeyError, TypeError, ValueError) as e:
                print("stompbox: not using the kept effect:", repr(e))
        if pedal is None:
            pedal = effects.Pedal(first)
        try:
            self._put(pedal)
        except TooMuch as e:
            self.note = str(e)
            pedal = effects.Pedal(first)
            try:
                self._put(pedal)
            except TooMuch as e:
                # Nothing fits: open with the effect out of the signal path.
                self.note = "%s, so it starts bypassed" % e
                self.engine.set_bypass(True)
                self.engine.set_pedal(pedal)
            print("stompbox:", self.note)
        return self.pedal

    def _read(self):
        if self.settings is None:
            return None
        try:
            with open(self.settings) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return None
        state = saved.get("effect") if isinstance(saved, dict) else None
        return state if isinstance(state, dict) else None

    def touch(self):
        """Something to keep changed: it is written once it settles."""
        self._dirty = footswitch.ticks_ms()

    def save(self):
        """Write the effect and its knobs now."""
        self._dirty = None
        if self.settings is None or self.pedal is None:
            return
        try:
            with open(self.settings, "w") as f:
                json.dump({"effect": self.pedal.state()}, f)
        except OSError as e:
            print("stompbox: couldn't keep the effect:", e)

    def _settle(self):
        if self._dirty is not None \
                and footswitch.ticks_diff(footswitch.ticks_ms(), self._dirty) >= SETTLE_MS:
            self.save()

    # -- the loop ----------------------------------------------------------

    def service(self):
        """Call ten times a second or so: the MIDI switch, the audio, and
        the file."""
        for port in self.midi_ports:
            self.switches.read_port(port)
        self.engine.service()
        self._settle()

    def close(self):
        if self._dirty is not None:
            self.save()
        for port in self.midi_ports:
            try:
                port.close()
            except (OSError, AttributeError):
                pass
        self.midi_ports = []
        self.engine.close()
