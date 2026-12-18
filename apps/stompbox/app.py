# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The app: the rig, the screen, and what joins them.

A computer can set these in its environment; a board needs none of them:

    STOMPBOX_INPUT    the capture endpoint ID Live opens (Windows)
    STOMPBOX_OUT      the speaker's endpoint ID (Windows)
    STOMPBOX_CLOCK    auto, same or two: whether input and speaker share a clock
    STOMPBOX_TARGET   the frames a drift resampler holds between two clocks
    STOMPBOX_MIDI     the MIDI input the foot controller is on, such as
                      windows:FootCtrl (see `footswitch.open_input`)

A live input and a speaker on one device share a clock and pass straight
through. On different devices a drift resampler holds a ring between them.
While live the screen shows the latency: what the software path holds plus the
device engine's period on each side, four times a second.

What the app keeps between runs is in its data folder: the effect, its patch and
knobs in ``effect.json``, and the learned MIDI switch in ``switch.json``.
"""

import os

from applibs.app import connections
from applibs.app import data as appdata
from audiodev import pump
from multimer import ticks_diff, ticks_ms

from . import SAMPLE_RATE, effects, footswitch, inputs, meter, outputs
from .rig import KEEPS_UP, Rig, TooMuch

# A board can't run every effect in real time. Nothing fails, the sound just
# arrives in fragments, so the app measures the effect as it goes in, refuses
# one that takes more than KEEPS_UP on a board, and watches the pump against
# the clock while it plays.
WATCH_MS = 1000

#: The effect a new app opens with, when the guitar set has it.
FIRST_EFFECT = "Overdrive"

# The meter's bar is drawn ten times a second and falls a step each time, 20 dB
# a second, and the clip light stays on for a second after the last clip.
METER_MS = 100
CLIP_HOLD_MS = 1000

SETTINGS = "effect.json"
MIDI = "switch.json"

current = None  # the running App, for the console


def _env(name):
    fn = getattr(os, "getenv", None)
    return (fn(name) or None) if fn is not None else None


class App:
    def __init__(self, scope):
        self.scope = scope
        #: In a browser the page's microphone is the only input.
        self.browser = inputs.in_browser()
        self.all_effects = effects.names()
        self.guitar = effects.guitar_set()
        self.show_all = not self.guitar
        self.desktop = appdata.desktop()
        self.can_go_live = inputs.live_available()
        self.speaker = _env("STOMPBOX_OUT")
        folder = appdata.app_dir("stompbox")
        # A live input wants the pump-driven speaker: through audiodev's
        # player it would sit behind two Python-fed queues.
        output = self.make_output(connections.device(scope.follow("audio.out", self._moved)))
        self.rig = Rig(output, settings=appdata.join(folder, SETTINGS),
                       midi=appdata.join(folder, MIDI),
                       channels=inputs.usb_channels(),
                       enforce=not self.desktop,
                       on_bypass=self._bypass_changed,
                       on_learn=self._switch_learned)
        self.output = output
        self.screen = None
        self._lat = []          # the last second of latency samples
        # None, not 0: ticks_diff against 0 is meaningless where ticks_ms
        # starts near the top of its range (the Windows port does).
        self._lat_t = None
        self._lat_print = None
        self._heard_mic = False
        # A browser holds the page up whenever the computer is busy, so the
        # pump falls behind there for reasons the effect has no part in: the
        # load it measured is the figure that holds.
        self._watching = pump.available("now") and not self.desktop and not self.browser
        self._behind = None
        self._watch_t = None
        self._watch_quiet = False
        self._watch_frames = 0
        #: What the meter shows: the bar's lit steps, and the clip light.
        self.level_steps = 0
        self.clip = False
        self._meter_t = None
        self._clip_t = None
        self.midi_names = ""

    @property
    def engine(self):
        return self.rig.engine

    @property
    def switches(self):
        return self.rig.switches

    def make_output(self, device=None):
        """The speaker: the pump's own WASAPI one where there is one, else
        the board's output or the computer's *device*. WASAPI is opened by an
        endpoint ID, which the picker doesn't list, so only STOMPBOX_OUT
        picks one there."""
        if outputs.WasapiOutput.available():
            return outputs.WasapiOutput(self.speaker)
        return outputs.DefaultOutput(device=device)

    def _moved(self, endpoints):
        """Another sound output was chosen: play on it from here."""
        device = connections.device(endpoints)
        if outputs.WasapiOutput.available() and device is not None:
            self.status("WASAPI speakers are picked with STOMPBOX_OUT here")
            return
        try:
            self.output = self.make_output(device)
        except (OSError, ImportError, ValueError) as e:
            self.status("Can't play on that output: %s" % e)
            return
        self.engine.set_output(self.output)
        if self.screen is not None:
            self.screen.out_label.set_text(self.output.describe())

    # -- the input -----------------------------------------------------------

    def go_live(self):
        """The input through the effect, from now on."""
        target = _env("STOMPBOX_TARGET")
        try:
            inp = inputs.open_live(_env("STOMPBOX_INPUT"), self.speaker,
                                   _env("STOMPBOX_CLOCK") or "auto",
                                   int(target) if target else None)
        except (OSError, ImportError, ValueError, TypeError, RuntimeError) as e:
            self.status("Can't open the live input: %s" % e)
            return
        self.use_input(inp)

    def use_input(self, inp):
        """Play *inp*, a live input, through the effect."""
        self.engine.set_input(inp)
        out = getattr(self.output, "name", "the output")
        if getattr(inp, "clocks", 1) == 1:
            clock = "one clock: straight through"
        else:
            clock = ("two clocks: a drift resampler holds %.0f ms between them"
                     % (inp.target * 1000 / inp.sample_rate))
        route = "%s > %s, %s" % (getattr(inp, "name_in", "input"), out, clock)
        print("live:", route)
        if self.screen is not None:
            self.screen.show_route(route)
        self.status("Live, %d Hz" % inp.sample_rate, good=True)
        self.engine.play()
        self._watch_t = None

    # -- the effect --------------------------------------------------------

    def picker_groups(self):
        """What the picker offers: the guitar set by group, then, with Show
        all, every other effect under "More"."""
        groups = []
        for group, name in self.guitar:
            if not groups or groups[-1][0] != group:
                groups.append((group, []))
            groups[-1][1].append(name)
        if self.show_all:
            shown = set(n for _, n in self.guitar)
            rest = [n for n in self.all_effects if n not in shown]
            if rest:
                groups.append(("More", rest))
        return groups

    def _redraw(self):
        pedal = self.rig.pedal
        if self.screen is None or pedal is None:
            return
        self.screen.show_pedal(pedal)
        self.screen.show_bypass(self.rig.bypassed)
        self.screen.show_chain_load(None, self._behind)

    def open_picker(self):
        self.screen.show_picker(self.picker_groups(), self.show_all)

    def close_picker(self):
        self.screen.hide_picker()

    def set_show_all(self, on):
        self.show_all = on or not self.guitar
        self.open_picker()

    def pick(self, name):
        """Put effect *name* in the signal path."""
        try:
            pedal = self.rig.choose(name)
        except TooMuch as e:
            self.status(str(e))
            return
        except (ValueError, MemoryError, OSError, RuntimeError) as e:
            self.status("Can't use %s: %s" % (name, e))
            return
        self._behind = None
        self._watch_t = None
        self.close_picker()
        self._redraw()
        if pedal.load is not None:
            self.status("%s takes %d%% of real time here" % (pedal.title, int(pedal.load * 100 + 0.5)))

    def turn(self, key, value):
        """A knob on the effect."""
        self.rig.turn(key, value)

    def set_patch(self, index):
        self.rig.set_patch(index)
        if self.screen is not None and self.rig.pedal is not None:
            self.screen.show_knobs(self.rig.pedal)

    def toggle_bypass(self):
        """The footswitch: the effect out of the signal path, or back in."""
        self._bypass_changed(self.rig.toggle_bypass())

    def _bypass_changed(self, bypassed):
        self._behind = None
        self._watch_t = None
        if self.screen is not None:
            self.screen.show_bypass(bypassed)
        title = self.rig.pedal.title if self.rig.pedal is not None else "The effect"
        self.status("%s %s" % (title, "bypassed" if bypassed else "on"), good=not bypassed)

    def set_master(self, level):
        self.engine.set_master(level)
        if self.screen is not None:
            self.screen.show_master(level)

    def status(self, text, good=False):
        print(text)
        if self.screen is not None:
            self.screen.show_status(text, good)

    # -- the foot controller -------------------------------------------------

    def open_midi(self):
        try:
            self.rig.midi_ports, self.midi_names = footswitch.open_input()
        except (OSError, ImportError, ValueError, IndexError) as e:
            self.rig.midi_ports, self.midi_names = [], ""
            print("stompbox: no MIDI in:", e)
        if self.midi_names:
            print("stompbox: MIDI in from", self.midi_names)
        if self.screen is not None:
            self.screen.show_midi(self.midi_names, self.switches.learned(), False)

    def learn_switch(self, on):
        """Learn the controller's switch, or stop."""
        if not on:
            self.switches.learn(None)
            self.status("MIDI learn stopped")
        elif not self.rig.midi_ports:
            self.status("No MIDI input to learn from: plug the controller in and reopen the app")
            on = False
        else:
            self.switches.learn(0)
        if self.screen is not None:
            self.screen.show_midi(self.midi_names, self.switches.learned(), on)

    def _switch_learned(self, slot, msg):
        if msg is None:
            self.status("Press the switch that should bypass the effect", good=True)
            return
        print("stompbox: the bypass switch is", footswitch.describe(msg))
        self.status("Learned %s" % footswitch.describe(msg), good=True)
        if self.screen is not None:
            self.screen.show_midi(self.midi_names, self.switches.learned(), False)

    # -- the loop --------------------------------------------------------------

    def tick(self):
        try:
            self._tick()
        except Exception as e:  # noqa: BLE001 - LVGL swallows a timer's errors
            if not getattr(self, "_tick_err", False):
                self._tick_err = True
                print("tick failed:", repr(e))

    def _tick(self):
        self.rig.service()
        self._meter()
        if self.browser and not self._heard_mic:
            inp = self.engine.input
            if inp is not None and getattr(inp, "listening", False):
                self._heard_mic = True
                self.status("Live, %d Hz" % inp.sample_rate, good=True)
        if self._watching:
            self._watch()
        try:
            self._latency()
        except Exception as e:  # noqa: BLE001 - a readout never stops the app
            if not getattr(self, "_lat_err", False):
                self._lat_err = True
                print("latency readout failed:", repr(e))

    def _meter(self):
        """Move the level bar and the clip light, ten times a second."""
        now = ticks_ms()
        if self._meter_t is not None and ticks_diff(now, self._meter_t) < METER_MS:
            return
        self._meter_t = now
        level, clipped = self.engine.level()
        # Up at once, down a step at a time, as a peak meter falls.
        steps = max(meter.steps(level), self.level_steps - 1)
        if clipped:
            self._clip_t = now
        elif self._clip_t is not None and ticks_diff(now, self._clip_t) >= CLIP_HOLD_MS:
            self._clip_t = None
        clip = self._clip_t is not None
        if steps == self.level_steps and clip == self.clip:
            return  # nothing to redraw
        self.level_steps = steps
        self.clip = clip
        if self.screen is not None:
            self.screen.show_level(steps, clip)

    def _watch(self):
        """Measure the effect against the clock while it plays, and say when
        it falls behind: the measurement at choosing time is a guess, and this
        is what the board actually does."""
        now = ticks_ms()
        if self._watch_t is None:
            self._watch_t = now
            self._watch_frames = pump.now()
            return
        ms = ticks_diff(now, self._watch_t)
        if ms < WATCH_MS:
            return
        speed = (pump.now() - self._watch_frames) * 1000 / (ms * SAMPLE_RATE)
        self._watch_t = None
        if speed == 0:
            # No sound yet (a browser waits for a tap), so the next second,
            # which the sound starts part way through, doesn't count either.
            self._watch_quiet = True
            return
        if self._watch_quiet:
            self._watch_quiet = False
            return
        behind = speed if speed < KEEPS_UP else None
        if behind != self._behind and self.screen is not None:
            self.screen.show_chain_load(None, behind)
        if behind is not None and self._behind is None:
            self.status("The board runs at %d%% of real time: bypass the effect or choose a lighter one"
                        % (speed * 100))
        self._behind = behind

    def _latency(self):
        """Sample the latency four times a second and show the last second's
        mean, so the figure moves with the path but doesn't flicker."""
        now = ticks_ms()
        if self._lat_t is not None and ticks_diff(now, self._lat_t) < 250:
            return
        self._lat_t = now
        got = self.engine.latency() if self.engine.input is not None else None
        if got is None:
            return
        self._lat.append(got)
        if len(self._lat) > 4:
            self._lat.pop(0)
        n = len(self._lat)
        total = sum(x[0] for x in self._lat) / n
        held = sum(x[1] for x in self._lat) / n
        periods = sum(x[2] for x in self._lat) / n
        inp = self.engine.input
        extra = ""
        if getattr(inp, "drift", None) is not None:
            extra = ", %+.0f ppm, %d underruns" % (inp.drift.ppm, inp.drift.underruns)
        if self.screen is not None:
            self.screen.show_latency(total, held, periods, extra)
        if self._lat_print is None or ticks_diff(now, self._lat_print) >= 5000:
            self._lat_print = now
            print("latency %.1f ms = held %.1f + periods %.1f%s"
                  % (total, held, periods, extra))

    # -- start and stop --------------------------------------------------------

    def close(self):
        global current
        current = None
        self.rig.close()

    def begin(self):
        from . import ui

        self.screen = ui.Screen(self, self.scope)
        self.screen.out_label.set_text(self.output.describe())
        names = [n for _, n in self.guitar] or self.all_effects
        first = FIRST_EFFECT if FIRST_EFFECT in names else (names[0] if names else None)
        self.open_midi()
        self.rig.start(first)
        self._redraw()
        self.set_master(self.engine.master)
        # A refused effect's note leads the one line of status, and never
        # hides what the user must do next or why there is no sound.
        note = self.rig.note
        lead = note + ". " if note else ""
        if self.can_go_live:
            self.go_live()
            inp = self.engine.input
            if self.browser and inp is not None:
                self.status(lead + "Tap the page to let Stompbox hear your microphone")
            elif note and inp is not None:
                self.status(note)
        else:
            self.status(lead + "This device has no audio input for Stompbox to play")
        self.scope.every(10, lambda t: self.tick())


def start(scope):
    global current
    try:
        current = App(scope)
    except (OSError, ImportError) as e:  # no speaker: a remote display, none chosen, or no audio transport
        current = None
        from applibs.ui import look

        look.missing(scope, "missing: speaker", "Stompbox needs a speaker: %s" % e)
        return
    scope.on_close(current.close)
    current.begin()
