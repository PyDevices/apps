# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The app: the engine, the screen, and what joins them.

A computer can set these in its environment; a board needs none of them:

    STOMPBOX_CLIPS    the folder of WAV clips
    STOMPBOX_INPUT    the capture endpoint ID Live opens (Windows)
    STOMPBOX_OUT      the speaker's endpoint ID (Windows)
    STOMPBOX_LIVE     set to anything: open on Live
    STOMPBOX_CLOCK    auto, same or two: whether input and speaker share a clock
    STOMPBOX_TARGET   the frames a drift resampler holds between two clocks
    STOMPBOX_MIDI     the MIDI input the foot controller is on, such as
                      windows:FootCtrl (see `footswitch.open_input`)

A live input and a speaker on one device share a clock and pass straight
through. On different devices a drift resampler holds a ring between them.
While live on Windows the screen shows the latency: what the software path
holds plus the device engine's period on each side, four times a second.
"""

import os

from applibs.app import connections
from applibs.app import data as appdata
from applibs.app import places
from applibs.ui import look
from audiodev import pump
from multimer import ticks_diff, ticks_ms

from . import SAMPLE_RATE, effects, engine, footswitch, inputs, meter, outputs, presets, ui

FOLDER = "guitar-clips"  # the kind of file, for applibs.app.places

# A board can't run every chain in real time. Nothing fails, the sound just
# arrives in fragments, so the app measures each pedal as it goes on the board,
# refuses one that would take the chain past KEEPS_UP on a board, and watches
# the pump against the clock while it plays.
WATCH_MS = 1000
KEEPS_UP = 0.9

#: The pedal a new app opens with, when the guitar set has it.
FIRST_PEDAL = "Overdrive"

# The meter's bar is drawn ten times a second and falls a step each time, 20 dB
# a second, and the clip light stays on for a second after the last clip.
METER_MS = 100
CLIP_HOLD_MS = 1000

current = None  # the running App, for the console


def _env(name):
    fn = getattr(os, "getenv", None)
    return (fn(name) or None) if fn is not None else None


def clips_folders():
    """``$STOMPBOX_CLIPS`` on a computer when it is set, else where
    `applibs.app.places` keeps ``guitar-clips``: a computer's Music/guitar-clips,
    or a board's ``/usb/guitar-clips``, ``/sd/guitar-clips``,
    ``/guitar-clips`` and ``/data/guitar-clips``."""
    chosen = _env("STOMPBOX_CLIPS") if appdata.desktop() else None
    if chosen:
        return [chosen.replace("\\", "/")]
    return places.folders(FOLDER)


def clips_where(folders):
    """Where the clips go, for a message."""
    if len(folders) == 1:
        return places.shown(folders[0])
    return places.where_text(FOLDER)


def is_dir(path):
    try:
        return (os.stat(path)[0] & 0x4000) != 0
    except OSError:
        return False


def find_clips(folder):
    """Every WAV in the folder and the folders under it, by name."""
    found = []
    stack = [folder]
    while stack:
        d = stack.pop()
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            p = d + "/" + n
            if is_dir(p):
                stack.append(p)
            elif n.lower().endswith(".wav"):
                found.append(p)
    found.sort(key=lambda p: p.lower())
    return found


class App:
    def __init__(self, scope):
        self.scope = scope
        #: In a browser the page's microphone is the only input: no clips.
        self.browser = inputs.in_browser()
        self.folders = [] if self.browser else clips_folders()
        self.clips = []
        for folder in self.folders:
            self.clips.extend(find_clips(folder))
        self._heard_mic = False
        self.all_effects = effects.names()
        self.guitar = effects.guitar_set()
        self.show_all = not self.guitar
        #: The slot the editor shows; past the last pedal, the picker.
        self.sel = 0
        self._replacing = False
        self.board_name = None
        self._boards = []
        self._live_loads = {}
        self._lead = None
        self.desktop = appdata.desktop()
        self.can_go_live = inputs.live_available()
        self.speaker = _env("STOMPBOX_OUT")
        # A live input wants the pump-driven speaker: through audiodev's
        # player it would sit behind two Python-fed queues.
        self.output = self.make_output(connections.device(scope.follow("audio.out", self._moved)))
        self.engine = engine.Engine(self.output, channels=inputs.usb_channels())
        self.screen = None
        self._clip = None       # the clip Live took over from
        self._play_t = None
        self._lat = []          # the last second of latency samples
        # None, not 0: ticks_diff against 0 is meaningless where ticks_ms
        # starts near the top of its range (the Windows port does).
        self._lat_t = None
        self._lat_print = None
        # A browser holds the page up whenever the computer is busy, so the
        # pump falls behind there for reasons the pedals have no part in: the
        # load each pedal measured is the figure that holds.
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
        #: The foot controller: one learned switch per pedal.
        self.switches = footswitch.Switches(
            on_press=self._switch_pressed, on_learn=self._switch_learned,
            path=appdata.join(appdata.app_dir("stompbox"), "midi.json"))
        self.midi_ports = []
        self.midi_names = ""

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

    # -- names for the screen ------------------------------------------------

    def clip_names(self):
        roots = [f.rstrip("/") + "/" for f in self.folders]
        names = []
        for p in self.clips:
            for root in roots:
                if p.startswith(root):
                    p = p[len(root):]
                    break
            names.append(p)
        return names

    # -- what the screen asks for --------------------------------------------

    def pick_clip(self, index):
        if not (0 <= index < len(self.clips)):
            return
        path = self.clips[index]
        try:
            inp = inputs.ClipInput(path)
        except (OSError, ValueError, MemoryError) as e:
            self.status("Can't play that clip: %s" % e)
            return
        self.engine.set_input(inp)
        if self.engine.playing:
            self._play_t = ticks_ms()
        self.status("%s, %d Hz, %.1f s" % (inp.name(), inp.file_rate, inp.seconds))

    def go_live(self):
        """The input through the effect, from now on."""
        self._clip = self.engine.input if self.engine.input is not None \
            and self.engine.input.kind == "clip" else self._clip
        target = _env("STOMPBOX_TARGET")
        try:
            inp = inputs.open_live(_env("STOMPBOX_INPUT"), self.speaker,
                                   _env("STOMPBOX_CLOCK") or "auto",
                                   int(target) if target else None)
        except (OSError, ImportError, ValueError, TypeError, RuntimeError) as e:
            self.status("Can't open the live input: %s" % e)
            if self.screen is not None:
                self.screen.show_live_button(False)
            return
        self._play_t = None
        self.engine.set_input(inp)
        out = getattr(self.output, "name", "the output")
        if inp.clocks == 1:
            clock = "One clock: straight through"
        else:
            clock = ("Two clocks: a drift resampler holds %.0f ms between them"
                     % (inp.target * 1000 / inp.sample_rate))
        route = "%s  %s  %s" % (inp.name_in, ui.lv.SYMBOL.RIGHT, out)
        print("live:", route, "|", clock)
        if self.screen is not None:
            self.screen.show_live(route, clock)
        self.status("Live, %d Hz" % inp.sample_rate, good=True)
        if self.screen is not None and isinstance(inp, inputs.UsbInput):
            # The first full redraw competes with the pump for memory
            # bandwidth. Paint the new controls before the speaker starts.
            ui.lv.refr_now(None)
        self.engine.play()
        self._watch_t = None

    def go_clips(self):
        """Back to the clip Live took over from, stopped."""
        self.engine.stop()
        self.engine.set_input(self._clip)
        self._lat = []
        if self.screen is not None:
            self.screen.show_clips()
            self.screen.show_playing(False)
        self.status("Live is off")

    def set_live(self, on):
        if on:
            self.go_live()
        else:
            self.go_clips()

    # -- the board ---------------------------------------------------------------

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
        if self.screen is None:
            return
        pedals = self.engine.pedals
        self.screen.show_board(pedals, self.sel)
        if self.sel < len(pedals) and not self._replacing:
            self.screen.show_editor(pedals[self.sel])
        else:
            self.screen.show_picker(self.picker_groups(), self.show_all, self._replacing)
        self.screen.show_chain_load(self.engine.load(), self._behind)

    def select(self, index):
        """Edit the pedal at *index*; an empty slot opens the picker."""
        self.sel = max(0, min(index, len(self.engine.pedals)))
        self._replacing = False
        self._redraw()

    def _measure(self, pedal, channels):
        if channels == 1 and pedal.live_lead and pedal.name in self._live_loads:
            return self._live_loads[pedal.name]
        return effects.measure(pedal.name, channels=channels, live_lead=pedal.live_lead)

    def add_pedal(self, name):
        """Put effect *name* in the selected slot: in place of the pedal
        there when changing it, else after the last one."""
        pedal = effects.Pedal(name)
        replacing = self._replacing and self.sel < len(self.engine.pedals)
        index = self.sel if replacing else len(self.engine.pedals)
        channels = self.engine.channels_before(index)
        try:
            pedal.load = self._measure(pedal, channels)
        except (OSError, ValueError, MemoryError, RuntimeError) as e:
            print("couldn't measure %s: %r" % (name, e))
        if pedal.load is not None:
            others = sum(p.load or 0 for i, p in enumerate(self.engine.pedals)
                         if p.on and not (replacing and i == self.sel))
            total = others + pedal.load
            if total > KEEPS_UP and not self.desktop:
                self.status("%s would take the board to %d%% of real time: too much here"
                            % (pedal.title, int(total * 100)))
                return
        try:
            if replacing:
                self.engine.replace(self.sel, pedal)
            else:
                self.sel = self.engine.add(pedal)
        except (ValueError, MemoryError, OSError) as e:
            self.status("Can't add %s: %s" % (pedal.title, e))
            return
        self._replacing = False
        self._behind = None
        self._watch_t = None
        self._redraw()
        if pedal.load is not None:
            self.status("%s takes %d%% of real time here" % (pedal.title, int(pedal.load * 100 + 0.5)))

    def toggle(self, index):
        """The footswitch: the pedal at *index* in or out of the chain."""
        if not (0 <= index < len(self.engine.pedals)):
            self.select(index)
            return
        p = self.engine.pedals[index]
        self.engine.set_on(index, not p.on)
        self._behind = None
        self._watch_t = None
        if self.screen is not None:
            self.screen.show_pedal_state(index)
            self.screen.show_chain_load(self.engine.load(), None)
        self.status("%s %s" % (p.title, "on" if p.on else "off"), good=p.on)

    def move_selected(self, step):
        if self.sel >= len(self.engine.pedals):
            return
        self.sel = self.engine.move(self.sel, self.sel + step)
        self._redraw()

    def remove_selected(self):
        if self.sel >= len(self.engine.pedals):
            return
        p = self.engine.remove(self.sel)
        self.sel = min(self.sel, len(self.engine.pedals))
        self._redraw()
        self.status("%s taken off the board" % p.title)

    def change_selected(self):
        """Open the picker to swap the selected pedal for another."""
        if self.sel < len(self.engine.pedals):
            self._replacing = True
            self._redraw()

    def set_show_all(self, on):
        self.show_all = on or not self.guitar
        self._redraw()

    def turn(self, key, value):
        """A knob on the selected pedal."""
        if self.sel < len(self.engine.pedals):
            self.engine.pedals[self.sel].set(key, value)
            if self.screen is not None:
                self.screen.show_pedal_state(self.sel)

    def set_patch(self, index):
        if self.sel < len(self.engine.pedals):
            p = self.engine.pedals[self.sel]
            p.set_patch(index)
            if self.screen is not None:
                self.screen.show_knobs(p)
                self.screen.show_pedal_state(self.sel)

    # -- the foot controller -------------------------------------------------------

    def open_midi(self):
        try:
            self.midi_ports, self.midi_names = footswitch.open_input()
        except (OSError, ImportError, ValueError, IndexError) as e:
            self.midi_ports, self.midi_names = [], ""
            print("stompbox: no MIDI in:", e)
        if self.midi_names:
            print("stompbox: MIDI in from", self.midi_names)
        if self.screen is not None:
            self.screen.show_midi(self.midi_names, self.switches.learned(), False)

    def learn_switches(self, on):
        """Learn the controller's switches, pedal 1 to 4, or stop."""
        if not on:
            self.switches.learn(None)
            self.status("MIDI learn stopped")
        elif not self.midi_ports:
            self.status("No MIDI input to learn from: plug the controller in and reopen the app")
            on = False
        else:
            self.switches.learn(0)
        if self.screen is not None:
            self.screen.show_midi(self.midi_names, self.switches.learned(), on)

    def _switch_learned(self, slot, msg):
        if msg is None:
            self.status("Press the switch for pedal %d" % (slot + 1), good=True)
            return
        print("stompbox: pedal %d's switch is %s" % (slot + 1, footswitch.describe(msg)))
        if self.switches.learning is None:
            self.status("Learned all four switches", good=True)
            if self.screen is not None:
                self.screen.show_midi(self.midi_names, self.switches.learned(), False)

    def _switch_pressed(self, slot):
        if slot < len(self.engine.pedals):
            self.toggle(slot)

    # -- boards ------------------------------------------------------------------

    def boards(self):
        """The starter boards, then the saved ones: what the menu lists."""
        starters = presets.starters()
        # A saved board can also be called Lead. Only the starter opts in.
        self._lead = next((b for b in starters if b["name"] == "Lead"), None)
        self._boards = starters + presets.saved()
        if self.screen is not None:
            self.screen.show_boards([b["name"] for b in self._boards])
        return self._boards

    def load_board(self, index):
        if not (0 <= index < len(self._boards)):
            return
        board = self._boards[index]
        pedals, missing = presets.pedals(board)
        channels = self.engine.channels_before(0)
        total = 0.0
        for p in pedals:
            p.live_lead = board is self._lead
            try:
                p.load = self._measure(p, channels)
            except (OSError, ValueError, MemoryError, RuntimeError):
                p.load = None
            if p.on:
                cost = p.load or 0
                if not self.desktop and total + cost > KEEPS_UP:
                    p.on = False
                else:
                    total += cost
                    channels = effects.pedal_channels(p.name, channels)
        self.engine.set_board(pedals)
        self.board_name = board["name"]
        self.sel = 0
        self._replacing = False
        self._behind = None
        self._watch_t = None
        self._redraw()
        note = "Board: %s" % board["name"]
        if missing:
            note += " (this build has no %s)" % ", ".join(missing)
        off = [p.title for p in pedals if not p.on]
        if off and not self.desktop:
            note += "; left off to keep up: %s" % ", ".join(off)
        self.status(note, good=not missing)

    def save_board(self, name):
        try:
            presets.save(name, self.engine.pedals)
        except OSError as e:
            self.status("Can't save the board: %s" % e)
            return
        self.board_name = name
        self.boards()
        self.status("Saved the board as %s" % name, good=True)

    def toggle_play(self):
        if self.engine.playing:
            self.engine.stop()
            self._play_t = None
        else:
            self.engine.play()
            self._play_t = ticks_ms()
        if self.screen is not None:
            self.screen.show_playing(self.engine.playing)

    def set_loop(self, on):
        self.engine.set_loop(on)
        if self.engine.playing:
            self._play_t = ticks_ms()
        if self.screen is not None:
            self.screen.show_loop(on)

    def set_master(self, level):
        self.engine.set_master(level)
        if self.screen is not None:
            self.screen.show_master(level)

    def status(self, text, good=False):
        print(text)
        if self.screen is not None:
            self.screen.show_status(text, good)

    # -- the loop --------------------------------------------------------------

    def tick(self):
        try:
            self._tick()
        except Exception as e:  # noqa: BLE001 - LVGL swallows a timer's errors
            if not getattr(self, "_tick_err", False):
                self._tick_err = True
                print("tick failed:", repr(e))

    def _tick(self):
        for port in self.midi_ports:
            self.switches.read_port(port)
        self.engine.service()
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
        s = self.screen
        if s is not None:
            if not self.engine.playing and self._play_t is not None:
                self._play_t = None
                s.show_playing(False)
            inp = self.engine.input
            if self._play_t is not None and inp is not None:
                at = ticks_diff(ticks_ms(), self._play_t) / 1000
                if self.engine.loop and inp.seconds:
                    at = at % inp.seconds
                s.show_position("%s / %s" % (_clock(at), _clock(inp.seconds)))
            elif inp is not None and inp.kind == "clip":
                s.show_position("-- / %s" % _clock(inp.seconds))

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
        """Measure the chain against the clock while it plays, and say when
        it falls behind: the measurement at adding time is a guess, and this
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
            self.screen.show_chain_load(self.engine.load(), behind)
        if behind is not None and self._behind is None:
            self.status("The board runs at %d%% of real time: switch a pedal off"
                        % (speed * 100))
        self._behind = behind

    def _latency(self):
        """Sample the latency four times a second and show the last second's
        mean, so the figure moves with the path but doesn't flicker."""
        now = ticks_ms()
        if self._lat_t is not None and ticks_diff(now, self._lat_t) < 250:
            return
        self._lat_t = now
        got = self.engine.latency() if self.engine.input is not None \
            and self.engine.input.kind == "live" else None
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
        if inp.drift is not None:
            extra = ", %+.0f ppm, %d underruns" % (inp.drift.ppm,
                                                   inp.drift.underruns)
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
        for port in self.midi_ports:
            try:
                port.close()
            except (OSError, AttributeError):
                pass
        self.midi_ports = []
        self.engine.close()

    def begin(self):
        self.screen = ui.Screen(self, self.scope)
        self.screen.out_label.set_text(self.output.describe())
        names = [n for _, n in self.guitar] or self.all_effects
        first = FIRST_PEDAL if FIRST_PEDAL in names else (names[0] if names else None)
        self.boards()
        # A second copy timed while the pump is playing includes the
        # running chain's work. Measure the live Lead pedals while idle.
        if self.engine.channels_before(0) == 1:
            for name in ("Distortion", "CabinetSim", "DigitalDelay", "Reverb"):
                if name in self.all_effects:
                    try:
                        self._live_loads[name] = effects.measure(name, channels=1, live_lead=True)
                    except (OSError, ValueError, MemoryError, RuntimeError):
                        pass
        self.open_midi()
        if first is not None:
            self.add_pedal(first)
        else:
            self._redraw()
        if self.browser:
            pass
        elif self.clips:
            self.screen.clip_dd.set_selected(0)
            self.pick_clip(0)
        else:
            self.status("No WAV files in %s" % clips_where(self.folders))
        self.set_loop(True)
        self.set_master(self.engine.master)
        if self.browser:
            self.go_live()
            inp = self.engine.input
            if inp is not None and inp.kind == "live":
                self.status("Tap the page to let Stompbox hear your microphone")
        elif self.can_go_live and _env("STOMPBOX_LIVE"):
            self.screen.show_live_button(True)
            self.go_live()
        self.scope.every(10, lambda t: self.tick())


def _clock(seconds):
    s = int(seconds)
    return "%d:%02d" % (s // 60, s % 60)


def start(scope):
    global current
    places.hold(scope)  # read-only, while the app is open
    try:
        current = App(scope)
    except (OSError, ImportError) as e:  # no speaker: a remote display, none chosen, or no audio transport
        current = None
        look.missing(scope, "missing: speaker", "Stompbox needs a speaker: %s" % e)
        return
    scope.on_close(current.close)
    current.begin()
