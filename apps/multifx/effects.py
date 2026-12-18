# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Pedals: one audioeffects effect each, behind the small shape the screen
and the engine use.

A pedal knows its effect's name, its knobs and patches, and whether it is on.
Its knobs are the effect's macros on the 0 to 127 scale, and each describes
itself for the screen::

    {"key": 0, "label": "Drive", "min": 0, "max": 127, "default": 64,
     "mode": "UNIPOLAR", "unit": ""}

The chain is wired when an effect is built, so the engine builds a pedal's
effect again whenever what feeds it changes, and the pedal carries its patch
and knob values across.
"""

import array
import time

import audiocore
import audiomixer

from audiodev import pump

from . import BLOCK_FRAMES, CHANNELS, SAMPLE_RATE

try:
    import audioeffects
except ImportError:  # main() says so; this module still imports
    audioeffects = None


# Units as a knob's face has room for them.
_SHORT = {"cents": "ct", "degrees": "deg", "semitones": "st", "dBFS": "dB"}


# These pedals process the two sides identically. A mono input can stay
# mono up to the first pedal that needs a stereo image, such as Reverb.
_MONO_PEDALS = ("Distortion", "CabinetSim", "DigitalDelay")


def mixer(channels=CHANNELS):
    """One voice and a block of signed 16-bit frames."""
    return audiomixer.Mixer(voice_count=1, sample_rate=SAMPLE_RATE,
                            channel_count=channels, bits_per_sample=16,
                            samples_signed=True, buffer_size=BLOCK_FRAMES * channels * 2)


def pedal_channels(name, channels):
    """How many channels to feed this effect from the preceding stage."""
    return channels if name in _MONO_PEDALS else CHANNELS


def _create(name, source, live_lead=False):
    # Use the same graph when timing a pedal and when playing it.
    if source.channel_count == 1:
        if live_lead and name == "Distortion":
            return audioeffects.create(name, source, SAMPLE_RATE, oversample=2)
        if pedal_channels(name, 1) == CHANNELS:
            stereo = mixer()
            stereo.voice[0].play(source)
            source = stereo
            if live_lead and name == "Reverb":
                from .live_reverb import LiveReverb

                return LiveReverb.create(source, SAMPLE_RATE)
    return audioeffects.create(name, source, SAMPLE_RATE)


def names():
    """Every effect this build carries, by name."""
    if audioeffects is None:
        return []
    return sorted(audioeffects.ALL, key=lambda n: n.lower())


def effect_class(name):
    return getattr(audioeffects, name)


def category(name):
    """The effect's own category: "Distortion", "Delay", "Reverb"."""
    cats = getattr(effect_class(name), "CATEGORIES", ()) or ("",)
    if cats[0] == "Effect Rack" and len(cats) > 1:
        return cats[1]
    return cats[0]


def display_name(name):
    cls = effect_class(name)
    return getattr(cls, "DISPLAY_NAME", None) or name


class Pedal:
    """One effect in one slot. ``on`` False is bypass: the engine leaves it
    out of the chain, and it keeps its knobs for when it comes back."""

    def __init__(self, name, on=True, patch=0, macros=None):
        cls = effect_class(name)
        self.name = name
        self.title = getattr(cls, "DISPLAY_NAME", None) or name
        self.on = bool(on)
        self.effect = None
        # A property of the starter, never stored in a saved board.
        self.live_lead = False
        #: The share of real time it took when measured, or None.
        self.load = None
        labels = tuple(cls.MACRO_LABELS)
        modes = getattr(cls, "MACRO_MODES", {})
        units = getattr(cls, "_MACRO_UNITS", {})
        patches = getattr(cls, "PATCHES", None) or {}
        self.patch_names = [patches[i][0] for i in sorted(patches)]
        first = patches[0][1] if 0 in patches else (64,) * len(labels)
        self._params = [
            {"key": i, "label": labels[i], "min": 0, "max": 127,
             "default": first[i] if i < len(first) else 64,
             "mode": modes.get(i, "UNIPOLAR"), "unit": units.get(i, "")}
            for i in range(len(labels))]
        self.patch = patch if patch in patches else (0 if patches else None)
        if macros is None:
            macros = patches[self.patch][1] if self.patch is not None else first
        self.macros = [float(v) for v in macros][:len(labels)]
        while len(self.macros) < len(labels):
            self.macros.append(64.0)

    # -- the effect --------------------------------------------------------

    def build(self, source):
        """Build the effect on *source* with this pedal's patch and knobs,
        and return its output. An effect built before is let go first."""
        self.release()
        fx = _create(self.name, source, self.live_lead)
        if self.patch:
            fx.program_change(self.patch)
        for i, v in enumerate(self.macros):
            if abs(fx.get_macro(i) - v) > 1e-6:
                fx.set_macro(i, v)
        self.effect = fx
        return fx.output

    def release(self):
        if self.effect is not None:
            fx, self.effect = self.effect, None
            fx.deinit()

    # -- knobs and patches ---------------------------------------------------

    def parameters(self):
        return self._params

    def set(self, key, value):
        value = max(0.0, min(127.0, float(value)))
        self.macros[key] = value
        if self.effect is not None:
            self.effect.set_macro(key, value)

    def get(self, key):
        return self.macros[key]

    def text(self, key):
        """What knob *key* stands for, in its own units: "720 Hz", "0.35"."""
        p = self._params[key]
        if p["mode"] == "TOGGLE":
            return "on" if self.macros[key] >= 64 else "off"
        if self.effect is None:
            return "%d" % int(self.macros[key])
        v = self.effect.macro(key)
        unit = _SHORT.get(p["unit"], p["unit"])
        a = abs(v)
        if unit == "Hz" and a >= 1000:
            return "%.1f kHz" % (v / 1000)
        if unit == "ms" and a >= 1000:
            return "%.2f s" % (v / 1000)
        if a >= 100 or (unit == "dB" and a >= 10):
            s = "%d" % int(round(v))
        elif a >= 10:
            s = "%.1f" % v
        else:
            s = "%.2f" % v
        return s + (" " + unit if unit else "")

    def set_patch(self, index):
        """Choose a patch: every knob moves to it."""
        if not (0 <= index < len(self.patch_names)):
            return
        self.patch = index
        self.macros = [float(v) for v in effect_class(self.name).PATCHES[index][1]]
        if self.effect is not None:
            self.effect.program_change(index)

    # -- saving --------------------------------------------------------------

    def state(self):
        return {"name": self.name, "on": self.on, "patch": self.patch,
                "macros": [round(v, 2) for v in self.macros]}

    @classmethod
    def from_state(cls, d):
        return cls(d["name"], on=d.get("on", True), patch=d.get("patch", 0),
                   macros=d.get("macros"))


def _test_tone(frames, channels):
    """A 110 Hz saw at about -9 dBFS: loud enough that drives drive and gates
    open."""
    tone = array.array("h", bytes(frames * channels * 2))
    period = SAMPLE_RATE // 110
    for i in range(frames):
        v = (i % period) * 24000 // period - 12000
        for ch in range(channels):
            tone[i * channels + ch] = v
    return audiocore.RawSample(tone, sample_rate=SAMPLE_RATE,
                               channel_count=channels)


def _now_s():
    if hasattr(time, "ticks_us"):
        return time.ticks_us()
    return time.perf_counter()


def _since_s(t0):
    if hasattr(time, "ticks_us"):
        return time.ticks_diff(time.ticks_us(), t0) / 1e6
    return time.perf_counter() - t0


# The pump's busy and audio microseconds where the last stretch began.
_seen = [None, None]
# The share of real time the pump takes while it plays, or None while that
# is not known: nothing has been learned since the graph last changed.
_share = [0.0]

# A stretch shorter than this, in microseconds of audio, is too few blocks to
# say how much of the processor the pump takes.
_SETTLE_US = 250000
_MOST = 0.95
_TRIES = 25


def _pump_now():
    if not pump.available():
        return None
    h = pump.health()
    if not h["running"]:
        return None
    return h["busy_us"], h["audio_us"]


def graph_changed():
    """Say that what the pump plays has changed, so the share it takes is
    learned afresh the next time a copy is timed."""
    now = _pump_now()
    _seen[:] = [None, None] if now is None else [now[0], now[1]]
    _share[0] = 0.0 if now is None else None


def _pump_share():
    """The share of the processor the pump takes while it plays, from what
    its own busy time grew by over a stretch no copy ran in. The pump's busy
    time counts the moments a copy held the processor in the middle of a
    block, so a stretch with a copy in it would read high. Waits, up to
    _TRIES sleeps of 20 ms (half a second) and the health calls between them,
    when the graph has just changed, and takes what the pump has done so far
    if it plays no faster than that."""
    for tries in range(_TRIES + 1):
        now = _pump_now()
        if now is None:
            _seen[:] = [None, None]
            _share[0] = 0.0
            return 0.0
        if _seen[0] is None or now[0] < _seen[0] or now[1] < _seen[1]:
            # The pump started since the last look.
            _seen[:] = [now[0], now[1]]
            _share[0] = None
        elif now[1] - _seen[1] >= _SETTLE_US or (tries == _TRIES and now[1] > _seen[1]):
            _share[0] = (now[0] - _seen[0]) / (now[1] - _seen[1])
            _seen[:] = [now[0], now[1]]
        if _share[0] is not None:
            return min(_share[0], _MOST)
        if tries < _TRIES:
            time.sleep_ms(20) if hasattr(time, "sleep_ms") else time.sleep(0.02)
    return 0.0


def _pump_mark():
    """Start the next stretch after the copy that just ran."""
    now = _pump_now()
    _seen[:] = [None, None] if now is None else [now[0], now[1]]


def measure(name, blocks=24, channels=CHANNELS, live_lead=False):
    """The share of real time *name* takes here: a copy of it renders
    *blocks* blocks of a test tone, timed. 0.3 is a third of each block's
    time; above 1.0 it can't keep up. None where the build can't pull a
    source by hand.

    A pump that is playing shares the processor with the copy, so the clock
    runs while the pump renders its own blocks. The share it takes is left
    out, which makes the figure what *name* takes once it is the one playing."""
    try:
        from audioutility import get_buffer
    except ImportError:
        if not hasattr(audiocore, "get_buffer"):
            return None

        def get_buffer(sample):
            result, buf = audiocore.get_buffer(sample)
            return result, bytes(buf)

    fx = _create(name, _test_tone(4096, channels), live_lead)
    try:
        get_buffer(fx.output)  # a lazy effect builds on its first pull
        frame_bytes = 2 * fx.output.channel_count
        got = 0
        shared = _pump_share()
        t0 = _now_s()
        for _ in range(blocks):
            _, buf = get_buffer(fx.output)
            got += len(buf) // frame_bytes
        spent = _since_s(t0)
    finally:
        fx.deinit()
        _pump_mark()
    if not got:
        return None
    return spent * (1 - shared) * SAMPLE_RATE / got


def _app_file(name):
    here = __file__.replace("\\", "/")
    return here[:here.rfind("/") + 1] + name


def guitar_set(path=None):
    """The curated pedals from pedals.txt, in its order, as (group, name)
    pairs. Names this build doesn't carry are left out."""
    # Imported here: applibs.app brings the screen with it, and the engine that
    # imports this module runs without one in the audio checks.
    from applibs.app import assets

    carried = set(names())
    found = []
    group = ""
    try:
        text = assets.read(path or _app_file("pedals.txt"))
    except OSError:
        return found
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("##"):
            group = line[2:].strip()
        elif line and not line.startswith("#") and line in carried:
            found.append((group, line))
    return found
