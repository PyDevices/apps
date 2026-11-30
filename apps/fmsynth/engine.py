# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The one place fmsynth meets the sound engine.

`Engine` hands voices and notes to ``audiofm`` (audiodsp). Everything the
app says to the engine goes through the calls here, and the engine is
given a voice only as its 155 bytes, so the app's own model never depends on
the engine's.

Where ``audiofm`` isn't installed the engine is `Silent`: it has the same
calls, makes no sound and keeps a log of what it was asked, so the editor
runs and can be checked without the engine. `Engine.name` says which one is
in use.

Between ``audiofm`` and the audio out stands the volume: one
``audiodynamics.Dynamics`` (audiodsp) as a limiter with make-up gain. Each
voice comes out of ``audiofm`` at a sixteenth of full scale so that sixteen
can't clip, which leaves one note quiet. The volume turns everything up, 12
dB to begin with, and the limiter holds what that would push over the top
just under full scale: a big chord is turned down smoothly instead of
clipping. `Engine.output` is what goes to the audio out.
"""

VOICES = 16
RATE = 48000
#: How many calls the silent engine remembers.
LOG_SIZE = 64

#: The volume in dB: as far up and down as it goes, and where it starts.
#: None is off.
VOLUME_MAX = 18
VOLUME_MIN = -41
VOLUME_DEFAULT = 12
#: The highest peak the limiter lets out, in dBFS.
CEILING_DB = -1.0
#: The limiter. It starts 3 dB under the ceiling and bends into it (the
#: knee); it catches a peak at once, from 1 ms before it arrives, so nothing
#: gets past; and it lets go at the pace of 2.5 s, so that a held chord whose
#: notes beat against each other isn't turned up and down with the beats.
_LIMITER = {"knee_db": 6, "attack_ms": 0, "release_ms": 2500, "lookahead_ms": 1}
#: Make-up gain that leaves nothing: 16-bit sound ends 96 dB down.
_OFF_DB = -120
#: After the volume is turned down the limiter's threshold goes up, this many
#: milliseconds later: the gain takes 20 ms to walk down, and a threshold
#: raised before it has would let a held chord over the ceiling.
_SETTLE_MS = 40
#: On a computer, the output to play to by its name, such as ``"Speakers
#: (USB Audio)"``; None plays to the default. Set it before the app starts.
DEVICE = None


class Silent:
    """Stands in for ``audiofm.Synth``: the same calls, no sound, and a log."""

    def __init__(self):
        self.log = []
        self.patch_bytes = None
        self.pitch_bend = 0.0
        self.mod_wheel = 0.0
        self.sustain = False

    def _note(self, *call):
        self.log.append(call)
        if len(self.log) > LOG_SIZE:
            del self.log[0]

    def press(self, note, velocity=100):
        self._note("press", note, velocity)

    def release(self, note):
        self._note("release", note)

    def release_all(self):
        self._note("release_all")


class Engine:
    """The sound engine, or its silent stand-in.

    *scope* is the app's scope: a desktop audio output runs its service on
    the app's timers. ``start()`` opens the audio out, and may be left out
    to run the engine with no sound (a test pulls the audio itself from
    ``output``, or from ``synth`` for the sound before the volume).
    """

    def __init__(self, scope=None, voices=VOICES, sample_rate=RATE):
        self.scope = scope
        self.sample_rate = sample_rate
        self.voices = voices
        self._out = None
        self._audiofm = None
        #: Reads the level, the load and the underruns off the audio out.
        self.monitor = None
        #: Why there is no sound, in a sentence, or None when there is.
        self.why = None
        #: The volume in dB, `VOLUME_MIN` to `VOLUME_MAX`, or None for off.
        self.volume = VOLUME_DEFAULT
        self._limiter = None
        self._threshold = CEILING_DB - VOLUME_DEFAULT
        self._settle = None
        try:
            import audiofm
        except ImportError:
            audiofm = None
        if audiofm is None:
            self.name = "silent"
            self.why = "audiofm isn't installed"
            self.synth = Silent()
            self.output = None
        else:
            import audiodynamics

            self.name = "audiofm"
            self._audiofm = audiofm
            self.synth = audiofm.Synth(voices=voices, sample_rate=sample_rate, channel_count=1)
            limiter = audiodynamics.Dynamics(audiodynamics.DYN_LIMIT, sample_rate=sample_rate, channel_count=1,
                                             threshold_db=CEILING_DB - self.volume, makeup_db=self.volume,
                                             **_LIMITER)
            limiter.play(self.synth)
            self._limiter = limiter
            #: What goes to the audio out: the synth through the volume.
            self.output = limiter

    @property
    def silent(self):
        return self._audiofm is None

    # ---- the voice ------------------------------------------------------------

    def patch(self, data):
        """Play *data*, a voice's 155 bytes, from the next note on."""
        if self._audiofm is None:
            self.synth.patch_bytes = bytes(data)
            self.synth._note("patch", len(data))
        else:
            self.synth.patch = self._audiofm.Patch.unpack(bytes(data))

    # ---- playing ----------------------------------------------------------------

    def press(self, note, velocity=100):
        self.synth.press(note, velocity)

    def release(self, note):
        self.synth.release(note)

    def release_all(self):
        self.synth.release_all()

    def pitch_bend(self, value):
        """*value* is -1.0 to 1.0."""
        self.synth.pitch_bend = value

    def mod_wheel(self, value):
        """*value* is 0.0 to 1.0."""
        self.synth.mod_wheel = value

    def sustain(self, down):
        self.synth.sustain = bool(down)

    # ---- the volume ------------------------------------------------------------------

    def set_volume(self, db):
        """Turn the sound up or down: *db* is `VOLUME_MIN` to `VOLUME_MAX`,
        or None for off. One note comes out *db* louder than ``audiofm``
        makes it; whatever that would push past `CEILING_DB` is held there.
        """
        if db is not None and not VOLUME_MIN <= db <= VOLUME_MAX:
            raise ValueError("the volume is %d to %d dB, or None for off" % (VOLUME_MIN, VOLUME_MAX))
        self.volume = db
        limiter = self._limiter
        if limiter is None:
            return
        if self._settle is not None:
            self._settle.deinit()
            self._settle = None
        if db is None:
            limiter.set(makeup_db=_OFF_DB)
            return
        threshold = CEILING_DB - db
        if threshold > self._threshold and self.scope is not None and self._out is not None:
            # Turned down while it plays: the gain walks down first, and the
            # threshold follows it up.
            limiter.set(makeup_db=db)
            self._settle = self.scope.after(_SETTLE_MS, self._settled)
        else:
            self._threshold = threshold
            limiter.set(threshold_db=threshold, makeup_db=db)

    def _settled(self, _timer=None):
        self._settle = None
        if self._limiter is not None and self.volume is not None:
            self._threshold = CEILING_DB - self.volume
            self._limiter.set(threshold_db=self._threshold)

    # ---- the audio out ------------------------------------------------------------

    def start(self):
        """Send the engine's sound to the board's or the computer's audio out."""
        if self._audiofm is None or self._out is not None:
            return
        try:
            import board_peripherals as bp
            from audiodev import AudioFormat

            named = {} if DEVICE is None else {"device": DEVICE}
            out = bp.audio_out(AudioFormat(self.sample_rate, 1, 16), latency="low", **named)
            if self.scope is not None:
                out.attach(self.scope)
            out.play(self.output)
        except Exception as e:  # no audio out here: the editor still runs, and says why
            self.why = "no audio out: %s" % (str(e) or type(e).__name__,)
            return
        self._out = out
        try:
            from .meters import Monitor

            self.monitor = Monitor(self.sample_rate, 1)
            self.monitor.attach(out)
        except Exception as e:  # the sound doesn't depend on its meter
            self.monitor = None
            print("fmsynth: no meter: %s" % (str(e) or type(e).__name__,))

    # ---- what the meter and the readout show ----------------------------------------

    def level(self):
        """The newest sound's peak, 0.0 to 1.0, as it goes to the audio out."""
        if self.monitor is None:
            return 0.0
        return max(self.monitor.levels())

    def load(self):
        """``(load, worst, underruns)``: what rendering costs as a percentage of
        the time it has, the slowest block's, and how often the audio out ran
        dry. The loads are None while there's nothing to measure."""
        if self.monitor is None:
            return None, None, 0
        return self.monitor.load()

    def close(self):
        out = self._out
        self._out = None
        if self._settle is not None:
            self._settle.deinit()
            self._settle = None
        if self.monitor is not None:
            try:
                self.monitor.detach()
            except Exception:
                pass
            self.monitor = None
        if out is not None:
            try:
                out.stop()
                out.close()
            except Exception:
                pass
