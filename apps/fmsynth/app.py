# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The app: the panel, the engine behind it and the keyboards in front.

`App` opens the bank, builds the panel and starts the engine, then plays
what every MIDI keyboard the program can reach sends: notes with their
velocity, pitch bend, the mod wheel, the sustain pedal, program changes to
pick a voice, and a 32-voice bank or a single voice as system exclusive.

It listens on every MIDI channel, or on the one chosen with the header's
MIDI button. On a board it hears the links chosen for MIDI in in Connections
(a computer over USB, a paired device over Bluetooth, a MIDI socket), and
moves when the choice changes. The GLOBAL page's VOLUME knob sets how loud it
plays, with a limiter after it (see `engine`). The header also shows a light for each note that arrives, the
level going to the audio out, what rendering costs and the underruns.

The channel, the volume and the bank and slot last played are
kept in the app's data folder and come back after a reboot (see `settings`).
"""

import sys

from . import meters as _meters
from . import midi as _midi
from . import panel_view
from . import settings as _settings
from .editor import Editor
from .engine import VOLUME_DEFAULT, VOLUME_MAX, VOLUME_MIN, Engine

#: How often the keyboards are read, in milliseconds.
MIDI_MS = 4
#: How often the settings are looked at, to be written once they settle.
SETTINGS_MS = 500
MOD_WHEEL_CC = 1
SUSTAIN_CC = 64
ALL_SOUND_OFF_CC = 120
ALL_NOTES_OFF_CC = 123
#: The channel choice that hears every channel.
OMNI = 0
CHANNELS = 16

#: The VOLUME knob's steps: 0 is off, then a dB a step from `VOLUME_MIN` up
#: to `VOLUME_MAX`.
VOLUME_STEPS = VOLUME_MAX - VOLUME_MIN + 1
VOLUME_STEP = VOLUME_DEFAULT - VOLUME_MIN + 1


def volume_db(step):
    """The volume in dB at the knob's *step*, or None for off."""
    return None if step <= 0 else VOLUME_MIN + step - 1


def volume_text(step):
    """What the knob's legend and the display say at *step*: "+12dB", "OFF"."""
    db = volume_db(step)
    if db is None:
        return "OFF"
    return ("+%ddB" if db > 0 else "%ddB") % db


#: The running app, for a console or a bench script: ``current.editor`` is
#: what the panel edits, ``current.engine`` the sound, and
#: ``current.parser.feed()`` plays MIDI bytes. None while the app isn't open.
current = None


def _folder(path):
    path = path.replace("\\", "/")
    return path.rsplit("/", 1)[0] if "/" in path else "."


class App:
    """The whole app on *scope*. ``main(scope)`` makes one."""

    def __init__(self, scope):
        global current
        self.scope = scope
        self.inputs = None
        #: Kept while the program runs, so the choice is still there when the
        #: app is opened again; the first time it opens, from the settings file.
        store = getattr(scope, "store", None)
        self.prefs = store() if store is not None else {}
        save_folder = getattr(scope, "data_dir", None)
        self.settings = _settings.Settings(save_folder)
        if not self.prefs.get("loaded"):
            kept = self.settings.load()
            self.prefs.update(kept)
            if kept["volume"] is None:
                del self.prefs["volume"]
            self.prefs["loaded"] = True
        #: The MIDI channel listened to, 1 to 16, or `OMNI` for all of them.
        self.channel = self.prefs.get("channel", OMNI)
        if not isinstance(self.channel, int) or not 0 <= self.channel <= CHANNELS:
            self.channel = OMNI
        #: The VOLUME knob's step, 0 to `VOLUME_STEPS`.
        self.volume = self.prefs.get("volume", VOLUME_STEP)
        if not isinstance(self.volume, int) or not 0 <= self.volume <= VOLUME_STEPS:
            self.volume = VOLUME_STEP
        self._light = _meters.Light()
        self._bar = _meters.Bar()
        self._ignored = False
        self._status = None
        here = _folder(__file__)
        # Banks are looked for in the app's data folder, in a patches folder
        # inside the package, and in the one beside it in a checkout.
        folders = [here + "/patches", _folder(here) + "/patches"]
        self.engine = Engine(scope)
        self.engine.set_volume(volume_db(self.volume))
        self.editor = Editor(self.engine, folders, save_folder)
        self._open_bank()
        self.engine.start()
        if self.engine.why:
            print("fmsynth: %s" % (self.engine.why,))
        text = self.engine.why or _meters.status_text(None, 0)
        self.panel = panel_view.build(self.editor, screen=scope.root, engine_text=text,
                                      engine_ok=self.engine.why is None, channel=self.channel,
                                      on_channel=self.set_channel,
                                      volume=self.volume, volume_steps=VOLUME_STEPS,
                                      volume_default=VOLUME_STEP, volume_text=volume_text,
                                      on_volume=self.set_volume,
                                      two_wheels=self._two_wheels())
        self.parser = _midi.Parser(self)
        self._timer = scope.every(MIDI_MS, self._midi_tick)
        self._meter_timer = scope.every(_meters.TICK_MS, self._meter_tick)
        self._status_timer = scope.every(_meters.STATUS_MS, self._status_tick)
        self._settings_timer = scope.every(SETTINGS_MS, self._settings_tick)
        scope.after(50, self._open_midi)
        follow = getattr(scope, "follow", None)
        if follow is not None:
            follow("midi.in", self._chosen_moved)
        scope.on_close(self.close)
        current = self

    # ---- what is kept ---------------------------------------------------------------

    def _open_bank(self):
        """The bank and slot last played, else the default bank's first voice."""
        editor = self.editor
        name = self.prefs.get("bank")
        path = None
        if isinstance(name, str):
            path = dict(editor.files()).get(name)
            if path is None:
                print("fmsynth: the bank %s isn't here any more" % (name,))
        try:
            if path is not None:
                editor.load(path)
            else:
                editor.open_default()
        except (OSError, ValueError) as e:
            print("fmsynth: no bank opened: %s" % (e,))
        slot = self.prefs.get("slot")
        if path is not None and isinstance(slot, int) and 0 < slot < 32:
            editor.select(slot)

    def kept(self):
        """What `settings` keeps, as it is now."""
        return {"channel": self.channel, "volume": self.volume,
                "bank": self.editor.file, "slot": self.editor.slot}

    def _settings_tick(self, _timer=None):
        self.prefs["bank"] = self.editor.file
        self.prefs["slot"] = self.editor.slot
        self.settings.update(self.kept())

    # ---- MIDI ---------------------------------------------------------------------

    def _open_midi(self, _timer=None):
        self.inputs = _midi.Inputs().open()
        if self.inputs.why:
            print("fmsynth: %s" % (self.inputs.why,))
        else:
            print("fmsynth: MIDI in from", ", ".join(self.inputs.names()) or self.inputs.kind)

    def _chosen_moved(self, _endpoints):
        """Other links were chosen for MIDI in on the board: read those instead."""
        inputs = self.inputs
        if inputs is None or inputs.kind not in ("board", "usb"):
            return  # not open yet (it reads the choice when it opens), or a computer's own ports
        inputs.open_chosen()
        print("fmsynth: MIDI in from", ", ".join(inputs.names()) or inputs.why)

    def _midi_tick(self, _timer=None):
        if self.inputs is not None:
            self.inputs.poll(self.parser)

    def hears(self, channel):
        """True when MIDI channel *channel*, counted from 0, is listened to."""
        return self.channel == OMNI or channel == self.channel - 1

    def set_channel(self, channel):
        """Listen on MIDI channel *channel*, 1 to 16, or on all with `OMNI`.

        Whatever sounds is released: its note off may come on a channel no
        longer heard.
        """
        if not 0 <= channel <= CHANNELS:
            raise ValueError("a MIDI channel is 1 to 16, or 0 for all")
        if channel == self.channel:
            return
        self.channel = channel
        self.prefs["channel"] = channel
        self.engine.sustain(False)
        self.engine.release_all()
        self.panel.set_channel(channel)

    def set_volume(self, step):
        """Set the volume to the knob's *step*: 0 is off, `VOLUME_STEPS` the
        most. It is remembered like the channel."""
        if not 0 <= step <= VOLUME_STEPS:
            raise ValueError("the volume's steps are 0 to %d" % VOLUME_STEPS)
        self.volume = step
        self.prefs["volume"] = step
        self.engine.set_volume(volume_db(step))
        self.panel.set_volume(step)

    def note_on(self, note, velocity, channel=0):
        # The light shows every note that arrives, in another colour when it
        # came on a channel that isn't listened to.
        heard = self.hears(channel)
        self._light.strike(velocity)
        self._ignored = not heard
        if heard:
            self.engine.press(note, velocity)

    def note_off(self, note, channel=0):
        if self.hears(channel):
            self.engine.release(note)

    def control(self, controller, value, channel=0):
        if not self.hears(channel):
            return
        if controller == MOD_WHEEL_CC:
            self.engine.mod_wheel(value / 127)
        elif controller == SUSTAIN_CC:
            self.engine.sustain(value >= 64)
        elif controller in (ALL_SOUND_OFF_CC, ALL_NOTES_OFF_CC):
            self.engine.release_all()

    def bend(self, value, channel=0):
        if not self.hears(channel):
            return
        self.engine.pitch_bend((value - 8192) / 8192)

    def program(self, number, channel=0):
        if not self.hears(channel):
            return
        self.editor.select(number % 32, tell=True)

    def sysex(self, message):
        try:
            self.editor.load_sysex(message)
        except ValueError as e:
            print("fmsynth: %s" % (e,))
            self.panel.flash("BAD CHECKSUM")

    # ---- the meter, the light and the readout ------------------------------------------

    def _meter_tick(self, _timer=None):
        panel = self.panel
        panel.set_meter(self._bar.tick(self.engine.level()) / _meters.BAR_TOP)
        panel.set_midi_light(self._light.tick() > 0, not self._ignored)

    def _status_tick(self, _timer=None):
        if self.engine.why:
            return
        load, _worst, underruns = self.engine.load()
        text = _meters.status_text(load, underruns)
        if text != self._status:
            self._status = text
            self.panel.set_status(text)

    # ---- closing ------------------------------------------------------------------

    def _two_wheels(self):
        """On a computer, split a mouse's two wheels: the main one turns the
        encoder with focus and the tilt (or thumb) wheel moves between the
        encoders. True when that's set up."""
        if getattr(sys, "platform", "") not in ("linux", "darwin", "win32"):
            return False
        # Only the display_driver that opened this window: importing it here would open another.
        driver = sys.modules.get("display_driver")
        if driver is None or not hasattr(driver, "set_wheel_mapping"):
            return False
        driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=True, navigate_sign=1)
        self._wheels = driver
        return True

    def close(self):
        global current
        if current is self:
            current = None
        driver = getattr(self, "_wheels", None)
        if driver is not None:
            self._wheels = None
            driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=False, navigate_sign=1)
        if self.inputs is not None:
            self.inputs.close()
            self.inputs = None
        self.engine.release_all()
        self.engine.close()
        self._settings_tick()
        self.settings.flush(self.kept())
        self.editor.on_change = None
