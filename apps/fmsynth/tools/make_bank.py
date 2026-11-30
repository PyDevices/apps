#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Build fmsynth/patches/fmsynth-01.syx: 32 original six-operator FM voices.

    make_bank.py                      write fmsynth/patches/fmsynth-01.syx
    make_bank.py --out FILE.syx       write the bank somewhere else
    make_bank.py --singles DIR        also write one single-voice .syx per patch
    make_bank.py --list               print the 32 names

The voices are defined below as plain Python, one block per sound, with a
comment on the idea behind it. They were designed here from FM principles
(which ratios make which spectra, how an envelope on a modulator moves the
brightness). None is copied from a factory bank or anyone's published patch.

The file formats are the classic public ones:

- bank: F0 43 00 09 20 00, 32 x 128 packed bytes, checksum, F7 (4104 bytes)
- single voice: F0 43 00 00 01 1B, 155 unpacked bytes, checksum, F7 (163 bytes)

Only the standard library is used.
"""

import argparse
import math
import os

VOICES_PER_BANK = 32
PACKED_SIZE = 128
SINGLE_SIZE = 155
BANK_SYSEX_SIZE = 4104
SINGLE_SYSEX_SIZE = 163
BANK_HEADER = bytes([0xF0, 0x43, 0x00, 0x09, 0x20, 0x00])
SINGLE_HEADER = bytes([0xF0, 0x43, 0x00, 0x00, 0x01, 0x1B])

CURVES = ("-lin", "-exp", "+exp", "+lin")
LFO_WAVES = ("triangle", "saw down", "saw up", "square", "sine", "sample hold")

# Which operators are heard (carriers) in each of the 32 algorithms. The rest
# modulate. Used here only to check that every voice has an audible carrier.
CARRIERS = {
    1: (1, 3), 2: (1, 3), 3: (1, 4), 4: (1, 4), 5: (1, 3, 5), 6: (1, 3, 5),
    7: (1, 3), 8: (1, 3), 9: (1, 3), 10: (1, 4), 11: (1, 4), 12: (1, 3),
    13: (1, 3), 14: (1, 3), 15: (1, 3), 16: (1,), 17: (1,), 18: (1,),
    19: (1, 4, 5), 20: (1, 2, 4), 21: (1, 2, 4, 5), 22: (1, 3, 4, 5),
    23: (1, 2, 4, 5), 24: (1, 2, 3, 4, 5), 25: (1, 2, 3, 4, 5),
    26: (1, 2, 4), 27: (1, 2, 4), 28: (1, 3, 6), 29: (1, 2, 3, 5),
    30: (1, 2, 3, 6), 31: (1, 2, 3, 4, 5), 32: (1, 2, 3, 4, 5, 6),
}


# ---------------------------------------------------------------------------
# Readable definitions
# ---------------------------------------------------------------------------

def _nearest_ratio(ratio):
    """The coarse and fine settings whose frequency ratio is nearest."""
    best = None
    for coarse in range(32):
        base = 0.5 if coarse == 0 else float(coarse)
        for fine in range(100):
            err = abs(math.log((base * (1 + fine / 100.0)) / ratio))
            key = (round(err, 9), fine)
            if best is None or key < best[0]:
                best = (key, coarse, fine)
    return best[1], best[2]


def _nearest_fixed(hz):
    """The coarse and fine settings for a fixed frequency in Hz (1 to 9772)."""
    best = None
    for coarse in range(4):
        for fine in range(100):
            err = abs(math.log((10.0 ** coarse) * (10.0 ** (fine / 100.0)) / hz))
            if best is None or err < best[0]:
                best = (err, coarse, fine)
    return best[1], best[2]


def op(ratio=1.0, hz=None, level=0, rates=(99, 99, 99, 99),
       levels=(99, 99, 99, 0), detune=0, vel=0, ams=0, rate_scale=0,
       scale=None):
    """One operator.

    ratio       frequency as a multiple of the note (0.5, 1, 3.5 ...)
    hz          a fixed frequency instead, in Hz
    level       output level 0-99: loudness for a carrier, brightness for a
                modulator
    rates       envelope rates 1-4, 99 is fastest
    levels      envelope levels 1-4; level 3 is the sustain, level 4 the rest
    detune      -7 to +7
    vel         velocity sensitivity 0-7
    ams         how much the LFO's amplitude depth reaches this operator, 0-3
    rate_scale  0-7: higher notes get faster envelopes
    scale       keyboard level scaling: (break note as a MIDI number,
                left depth, left curve, right depth, right curve)
    """
    if hz is not None:
        mode = 1
        coarse, fine = _nearest_fixed(hz)
    else:
        mode = 0
        coarse, fine = _nearest_ratio(ratio)
    brk, ldepth, lcurve, rdepth, rcurve = scale or (60, 0, "-lin", 0, "-lin")
    return {
        "rates": tuple(rates), "levels": tuple(levels),
        "break_point": brk - 21, "left_depth": ldepth, "right_depth": rdepth,
        "left_curve": CURVES.index(lcurve), "right_curve": CURVES.index(rcurve),
        "rate_scale": rate_scale, "ams": ams, "vel": vel, "level": level,
        "mode": mode, "coarse": coarse, "fine": fine, "detune": detune + 7,
    }


OFF = op(level=0)


def lfo(speed=35, delay=0, pitch=0, amp=0, wave="triangle", sync=True,
        pitch_sens=3):
    """The voice's LFO. pitch and amp are depths 0-99; pitch_sens is 0-7."""
    return {"speed": speed, "delay": delay, "pitch_depth": pitch,
            "amp_depth": amp, "sync": int(sync),
            "wave": LFO_WAVES.index(wave), "pitch_sens": pitch_sens}


def pitch_eg(rates=(99, 99, 99, 99), levels=(50, 50, 50, 50)):
    """The pitch envelope. Level 50 is in tune; it starts and ends at level 4."""
    return {"rates": tuple(rates), "levels": tuple(levels)}


def voice(name, algorithm, ops, feedback=0, transpose=0, key_sync=True,
          lfo=lfo(), pitch_eg=pitch_eg()):
    """A whole voice. ops maps operator number (1-6) to op(); missing ones
    are silent. transpose is in semitones, -24 to +24."""
    if len(name) > 10:
        raise ValueError("name longer than 10 characters: %r" % name)
    return {
        "name": name, "algorithm": algorithm, "feedback": feedback,
        "key_sync": int(key_sync), "transpose": transpose + 24,
        "lfo": dict(lfo), "pitch_eg": dict(pitch_eg),
        "ops": [dict(ops.get(n, OFF)) for n in range(1, 7)],
    }


# ---------------------------------------------------------------------------
# The bank
# ---------------------------------------------------------------------------

def bank():
    """The 32 voices, in bank order."""
    v = []

    # ---- Electric pianos --------------------------------------------------

    # Carriers that share a pitch are never equally loud in this bank. Two
    # equal, detuned carriers cancel completely once a second or so, which
    # sounds like a fault; unequal ones only breathe. Where three share a
    # pitch, the two outer detunes are one and two steps (or two and four)
    # on opposite sides, so they are never both against the middle one.

    # Three carrier/modulator pairs. Two detuned 1:1 pairs are the body and
    # bark harder with velocity; the third pair's modulator sits at 13x and
    # dies in a blink, which is the tine's "tink". The tine thins out up the
    # keyboard so the top doesn't turn to glass.
    v.append(voice("TINE DAWN", algorithm=5, feedback=3, ops={
        1: op(1, level=99, rates=(96, 30, 22, 55), levels=(99, 90, 0, 0), vel=2, rate_scale=3),
        2: op(1, level=70, rates=(96, 42, 28, 60), levels=(99, 72, 0, 0), vel=5, rate_scale=3),
        3: op(1, level=89, rates=(96, 30, 22, 55), levels=(99, 88, 0, 0), detune=1, vel=2, rate_scale=3),
        4: op(13, level=60, rates=(99, 62, 38, 70), levels=(99, 30, 0, 0), vel=6, rate_scale=4,
              scale=(72, 0, "-lin", 45, "-lin")),
        5: op(1, level=85, rates=(96, 28, 22, 55), levels=(99, 92, 0, 0), detune=-2, vel=2, rate_scale=3),
        6: op(1, level=66, rates=(96, 38, 28, 60), levels=(99, 75, 0, 0), detune=2, vel=4, rate_scale=3),
    }))

    # A reed piano: a 1:1 modulator with feedback growls when you dig in, and
    # a 3x modulator hollows the second carrier toward a clarinet-like reed.
    # A 7x click on the attack is the hammer.
    v.append(voice("REED KEYS", algorithm=9, feedback=5, ops={
        1: op(1, level=99, rates=(97, 36, 26, 62), levels=(99, 88, 0, 0), vel=2, rate_scale=2),
        2: op(1, level=74, rates=(97, 48, 30, 62), levels=(99, 70, 0, 0), vel=6, rate_scale=2),
        3: op(1, level=89, rates=(97, 38, 26, 62), levels=(99, 85, 0, 0), detune=-2, vel=2, rate_scale=2),
        4: op(3, level=64, rates=(97, 50, 30, 62), levels=(99, 60, 0, 0), vel=4, rate_scale=2),
        5: op(7, level=58, rates=(99, 74, 50, 70), levels=(99, 0, 0, 0), vel=5),
        6: op(1, level=50, rates=(99, 60, 40, 70), levels=(99, 50, 0, 0)),
    }))

    # A digital, glassy piano. One stack is plain; the two other carriers sit
    # at 2x and 4x and share a 9x modulator, so the attack has a crystal edge
    # that falls away to a soft octave shimmer.
    v.append(voice("GLASS EP", algorithm=19, feedback=2, ops={
        1: op(1, level=99, rates=(96, 34, 24, 55), levels=(99, 88, 0, 0), vel=2, rate_scale=3),
        2: op(2, level=64, rates=(96, 44, 28, 60), levels=(99, 60, 0, 0), vel=3, rate_scale=3),
        3: op(5, level=52, rates=(99, 66, 40, 60), levels=(99, 20, 0, 0), vel=4),
        4: op(2, level=84, rates=(96, 40, 26, 55), levels=(99, 80, 0, 0), detune=3, vel=3, rate_scale=3),
        5: op(4, level=76, rates=(96, 52, 30, 55), levels=(99, 55, 0, 0), detune=-3, vel=4, rate_scale=4),
        6: op(9, level=62, rates=(99, 58, 36, 60), levels=(99, 40, 0, 0), vel=5, rate_scale=4),
    }))

    # A mellow stage piano with its tremolo switched on. One quiet modulator
    # feeds three detuned carriers; the LFO's amplitude depth pulses them.
    v.append(voice("TREM SUITE", algorithm=22, feedback=1,
                   lfo=lfo(speed=32, amp=38, wave="sine", sync=False), ops={
        1: op(1, level=99, rates=(95, 30, 22, 52), levels=(99, 90, 0, 0), vel=2, ams=2, rate_scale=2),
        2: op(1, level=58, rates=(95, 40, 26, 55), levels=(99, 70, 0, 0), vel=4, rate_scale=2),
        3: op(1, level=88, rates=(95, 30, 22, 52), levels=(99, 90, 0, 0), detune=1, vel=2, ams=2, rate_scale=2),
        4: op(1, level=84, rates=(95, 30, 22, 52), levels=(99, 90, 0, 0), detune=-2, vel=2, ams=2, rate_scale=2),
        5: op(2, level=72, rates=(95, 46, 26, 52), levels=(99, 60, 0, 0), vel=3, ams=1, rate_scale=3),
        6: op(1, level=60, rates=(95, 42, 28, 55), levels=(99, 65, 0, 0), vel=4, rate_scale=2),
    }))

    # ---- Basses (an octave down) -----------------------------------------

    # A fingered bass. One carrier, three modulator branches: a 1:1 for the
    # round body, a 3x that fades fast for the finger's pluck, and a 5x tick.
    v.append(voice("FINGER BS", algorithm=16, feedback=4, transpose=-12, ops={
        1: op(1, level=99, rates=(98, 40, 24, 68), levels=(99, 92, 0, 0), vel=2),
        2: op(1, level=76, rates=(98, 52, 30, 68), levels=(99, 68, 40, 0), vel=4),
        3: op(3, level=66, rates=(99, 64, 40, 68), levels=(99, 35, 0, 0), vel=5),
        4: op(1, level=52, rates=(99, 50, 30, 68), levels=(99, 60, 0, 0)),
        5: op(1, level=58, rates=(98, 46, 30, 68), levels=(99, 60, 0, 0), detune=2, vel=3),
        6: op(5, level=50, rates=(99, 72, 50, 68), levels=(99, 0, 0, 0), vel=4),
    }))

    # A rubbery synth bass. The 1:1 modulator feeds back on itself at full,
    # which turns it into a sawtooth; its envelope closes like a filter, so
    # every note goes "wow".
    v.append(voice("RUBBER BS", algorithm=17, feedback=7, transpose=-12, ops={
        1: op(1, level=99, rates=(99, 50, 30, 70), levels=(99, 95, 85, 0), vel=1),
        2: op(1, level=84, rates=(99, 56, 36, 70), levels=(99, 62, 48, 0), vel=4),
        3: op(2, level=62, rates=(99, 60, 36, 70), levels=(99, 55, 30, 0), vel=3),
        4: op(2, level=54, rates=(99, 60, 40, 70), levels=(99, 40, 0, 0), detune=2),
        5: op(0.5, level=60, rates=(99, 50, 30, 70), levels=(99, 90, 80, 0)),
    }))

    # A sub bass that is nearly a sine, with a thump: the pitch envelope
    # starts a little sharp and drops in, and a short 1:1 modulator adds a
    # knock to the first few milliseconds.
    v.append(voice("SUB THUMP", algorithm=1, transpose=-12,
                   pitch_eg=pitch_eg(rates=(99, 72, 99, 99), levels=(62, 50, 50, 50)), ops={
        1: op(0.5, level=99, rates=(99, 40, 30, 62), levels=(99, 96, 90, 0), vel=1),
        2: op(0.5, level=58, rates=(99, 70, 40, 62), levels=(99, 40, 30, 0), vel=3),
        3: op(1, level=88, rates=(99, 46, 28, 62), levels=(99, 85, 60, 0), vel=2),
        4: op(1, level=62, rates=(99, 72, 40, 62), levels=(99, 30, 0, 0), vel=4),
    }))

    # A bright picked bass, like round-wound strings through a DI. The second
    # stack is three operators deep, so the pick attack is rich and wiry
    # before it settles to the fundamental.
    v.append(voice("WIRE BASS", algorithm=1, feedback=5, transpose=-12, ops={
        1: op(1, level=99, rates=(99, 42, 24, 68), levels=(99, 90, 0, 0), vel=2),
        2: op(1, level=80, rates=(99, 50, 28, 68), levels=(99, 70, 0, 0), vel=4),
        3: op(1, level=89, rates=(99, 44, 24, 68), levels=(99, 85, 0, 0), detune=2, vel=2),
        4: op(3, level=72, rates=(99, 56, 30, 68), levels=(99, 55, 0, 0), vel=4),
        5: op(1, level=66, rates=(99, 52, 30, 68), levels=(99, 60, 0, 0), detune=-2, vel=3),
        6: op(9, level=52, rates=(99, 70, 46, 68), levels=(99, 0, 0, 0), vel=5),
    }))

    # ---- Bells -----------------------------------------------------------

    # A big bell. A modulator at 3.5x puts partials between the harmonics,
    # which is what makes metal sound like metal. Two such pairs are detuned
    # against each other so the ring beats slowly, and a third adds a high
    # strike tone at 2x with a 7.07x modulator. It rings on after release.
    v.append(voice("TOWER BELL", algorithm=5, feedback=2, ops={
        1: op(1, level=99, rates=(98, 34, 22, 38), levels=(99, 88, 0, 0), vel=2),
        2: op(3.5, level=78, rates=(98, 36, 24, 38), levels=(99, 80, 0, 0), vel=3),
        3: op(1, level=89, rates=(98, 34, 22, 38), levels=(99, 88, 0, 0), detune=2, vel=2),
        4: op(3.5, level=74, rates=(98, 38, 24, 38), levels=(99, 76, 0, 0), detune=-3, vel=3),
        5: op(2, level=84, rates=(99, 46, 28, 42), levels=(99, 70, 0, 0), vel=3),
        6: op(7.07, level=70, rates=(99, 50, 30, 42), levels=(99, 50, 0, 0), vel=4),
    }))

    # Small, high, cold chimes. Carriers at 1x, 2x, 4x and an out-of-tune
    # 5.19x give a cluster of partials; an 11x modulator frosts the attack.
    v.append(voice("ICE CHIME", algorithm=23, feedback=3, transpose=12, ops={
        1: op(4, level=78, rates=(99, 54, 30, 46), levels=(99, 50, 0, 0), vel=3),
        2: op(1, level=99, rates=(99, 40, 24, 42), levels=(99, 85, 0, 0), vel=2),
        3: op(7, level=64, rates=(99, 52, 30, 46), levels=(99, 45, 0, 0), vel=4),
        4: op(2, level=90, rates=(99, 44, 26, 42), levels=(99, 80, 0, 0), detune=2, vel=2),
        5: op(5.19, level=80, rates=(99, 50, 28, 44), levels=(99, 60, 0, 0), vel=3),
        6: op(11, level=58, rates=(99, 58, 34, 46), levels=(99, 30, 0, 0), vel=5),
    }))

    # A gong. One carrier takes three modulator branches at ratios that share
    # no common factor (1.41, 2.37, 5.43). The 0.71x modulator comes up
    # slowly, so the sound blooms after the strike the way a gong does.
    v.append(voice("TEMPLE GNG", algorithm=16, feedback=3, transpose=-12, ops={
        1: op(1, level=99, rates=(96, 30, 20, 34), levels=(99, 90, 0, 0), vel=2),
        2: op(1.41, level=72, rates=(96, 34, 22, 34), levels=(99, 82, 0, 0), vel=3),
        3: op(2.37, level=70, rates=(96, 32, 22, 34), levels=(99, 85, 0, 0), vel=2),
        4: op(0.71, level=68, rates=(40, 28, 22, 34), levels=(99, 80, 0, 0)),
        5: op(3.3, level=62, rates=(99, 40, 24, 34), levels=(99, 60, 0, 0), vel=4),
        6: op(5.43, level=64, rates=(99, 44, 26, 34), levels=(99, 50, 0, 0), vel=4),
    }))

    # A music box comb: short, pure, an octave up. Each pair is a sine with a
    # brief high modulator, so the note pings and is gone.
    v.append(voice("MUSIC BOX", algorithm=5, feedback=0, transpose=12, ops={
        1: op(1, level=99, rates=(99, 42, 32, 46), levels=(99, 78, 0, 0), vel=2, rate_scale=3),
        2: op(4, level=62, rates=(99, 64, 40, 55), levels=(99, 30, 0, 0), vel=4, rate_scale=3),
        3: op(2, level=74, rates=(99, 46, 34, 46), levels=(99, 68, 0, 0), vel=3, rate_scale=3),
        4: op(9, level=54, rates=(99, 70, 44, 55), levels=(99, 0, 0, 0), vel=4, rate_scale=3),
        5: op(5, level=58, rates=(99, 62, 40, 55), levels=(99, 30, 0, 0), vel=4, rate_scale=4),
        6: op(12, level=50, rates=(99, 76, 50, 55), levels=(99, 0, 0, 0), vel=5),
    }))

    # ---- Brass -----------------------------------------------------------

    # Brass gets brighter as it gets louder. Here one feedback modulator (a
    # sawtooth) drives three detuned carriers, and its envelope overshoots on
    # the attack and settles: the "blat". Velocity opens it up.
    v.append(voice("BRASS SWEL", algorithm=22, feedback=7, ops={
        1: op(1, level=99, rates=(62, 50, 34, 58), levels=(99, 96, 92, 0), vel=1),
        2: op(1, level=74, rates=(54, 44, 30, 58), levels=(99, 84, 78, 0), vel=4),
        3: op(1, level=88, rates=(62, 50, 34, 58), levels=(99, 96, 92, 0), detune=1, vel=1),
        4: op(1, level=83, rates=(62, 50, 34, 58), levels=(99, 96, 92, 0), detune=-2, vel=1),
        5: op(2, level=80, rates=(58, 46, 34, 58), levels=(99, 88, 80, 0), detune=1, vel=3),
        6: op(1, level=80, rates=(54, 44, 30, 58), levels=(99, 86, 80, 0), vel=4,
              scale=(72, 0, "-lin", 30, "-lin")),
    }))

    # A horn section: three players, each a 1:1 pair, spread with detune and
    # given slightly different attacks so they don't speak as one.
    v.append(voice("HORN SECT", algorithm=5, feedback=6, ops={
        1: op(1, level=99, rates=(66, 50, 34, 60), levels=(99, 95, 90, 0), vel=1),
        2: op(1, level=78, rates=(58, 42, 30, 60), levels=(99, 82, 74, 0), vel=4),
        3: op(1, level=88, rates=(60, 50, 34, 60), levels=(99, 95, 90, 0), detune=2, vel=1),
        4: op(1, level=76, rates=(52, 42, 30, 60), levels=(99, 80, 72, 0), detune=1, vel=4),
        5: op(1, level=84, rates=(56, 50, 34, 60), levels=(99, 95, 90, 0), detune=-4, vel=1),
        6: op(1, level=78, rates=(50, 40, 30, 60), levels=(99, 84, 76, 0), detune=-1, vel=5),
    }))

    # A flugelhorn played softly: little modulation, a slow gentle attack,
    # and vibrato that arrives late, after the note has settled.
    v.append(voice("SOFT FLUGL", algorithm=3, feedback=3,
                   lfo=lfo(speed=34, delay=45, pitch=14, wave="sine", pitch_sens=3), ops={
        1: op(1, level=99, rates=(56, 46, 30, 56), levels=(99, 96, 92, 0), vel=2),
        2: op(1, level=70, rates=(48, 40, 30, 56), levels=(99, 82, 76, 0), vel=3),
        3: op(1, level=48, rates=(44, 40, 30, 56), levels=(99, 80, 70, 0), vel=2),
        4: op(1, level=88, rates=(54, 46, 30, 56), levels=(99, 96, 90, 0), detune=2, vel=2),
        5: op(2, level=58, rates=(48, 40, 30, 56), levels=(99, 78, 70, 0), vel=3),
        6: op(3, level=46, rates=(52, 44, 30, 56), levels=(99, 60, 50, 0), vel=3),
    }))

    # ---- Pads ------------------------------------------------------------

    # A warm pad from three soft 1:1 pairs, widely detuned so they drift
    # against each other. Slow in, slow out, and a slow LFO leans on the pitch.
    v.append(voice("WARM DRIFT", algorithm=5, feedback=4,
                   lfo=lfo(speed=18, pitch=10, wave="triangle", sync=False, pitch_sens=2), ops={
        1: op(1, level=99, rates=(50, 30, 26, 38), levels=(99, 95, 90, 0), vel=1),
        2: op(1, level=66, rates=(34, 28, 24, 38), levels=(99, 88, 80, 0), vel=2),
        3: op(1, level=89, rates=(47, 30, 26, 38), levels=(99, 95, 90, 0), detune=2, vel=1),
        4: op(2, level=60, rates=(30, 28, 24, 38), levels=(99, 85, 78, 0), detune=1, vel=2),
        5: op(1, level=85, rates=(44, 30, 26, 38), levels=(99, 95, 90, 0), detune=-4, vel=1),
        6: op(1, level=68, rates=(32, 28, 24, 38), levels=(99, 86, 80, 0), detune=-2, vel=2),
    }))

    # A choir "ah". A carrier placed on a harmonic and modulated at 1x makes
    # a bump in the spectrum there: a formant. Three carriers at 1x, 3x and
    # 9x stand in for the chest and the two vowel formants. Slow vibrato.
    v.append(voice("CHOIR AIR", algorithm=5, feedback=2,
                   lfo=lfo(speed=30, delay=30, pitch=12, wave="sine", pitch_sens=2), ops={
        1: op(1, level=99, rates=(46, 34, 28, 42), levels=(99, 95, 92, 0), vel=1),
        2: op(1, level=62, rates=(40, 30, 26, 42), levels=(99, 85, 80, 0), vel=2),
        3: op(3, level=84, rates=(44, 34, 28, 42), levels=(99, 92, 86, 0), detune=2, vel=1,
              scale=(60, 0, "-lin", 30, "-lin")),
        4: op(1, level=64, rates=(40, 30, 26, 42), levels=(99, 85, 78, 0), detune=-2, vel=2),
        5: op(9, level=66, rates=(40, 34, 28, 42), levels=(99, 88, 80, 0), detune=-1, vel=2,
              scale=(60, 0, "-lin", 50, "-lin")),
        6: op(1, level=60, rates=(36, 30, 26, 42), levels=(99, 80, 74, 0), vel=2),
    }))

    # A glassy pad that moves. Its high modulators rise slowly and then fall
    # back while the note is held, so the brightness swells and recedes.
    v.append(voice("NIGHT GLAS", algorithm=19, feedback=3,
                   lfo=lfo(speed=22, amp=20, pitch=6, wave="sine", sync=False, pitch_sens=2), ops={
        1: op(1, level=99, rates=(44, 30, 24, 36), levels=(99, 94, 88, 0), vel=1),
        2: op(2, level=60, rates=(30, 24, 20, 36), levels=(99, 80, 60, 0), vel=2),
        3: op(5, level=50, rates=(26, 22, 20, 36), levels=(99, 60, 40, 0), vel=2),
        4: op(2, level=86, rates=(40, 30, 24, 36), levels=(99, 92, 85, 0), detune=3, vel=1, ams=1),
        5: op(4, level=74, rates=(34, 28, 24, 36), levels=(99, 85, 70, 0), detune=-3, vel=1, ams=2),
        6: op(7, level=58, rates=(28, 22, 20, 36), levels=(99, 70, 45, 0), vel=3),
    }))

    # ---- Plucks ----------------------------------------------------------

    # A nylon string: soft thumb attack, warm body, quick decay. The 1:1
    # modulator falls fast, so the tone darkens as a real string does.
    v.append(voice("NYLON PLK", algorithm=2, feedback=4, ops={
        1: op(1, level=99, rates=(98, 42, 33, 58), levels=(99, 88, 0, 0), vel=2, rate_scale=3),
        2: op(1, level=74, rates=(99, 60, 36, 60), levels=(99, 50, 0, 0), vel=4, rate_scale=3),
        3: op(1, level=88, rates=(98, 44, 33, 58), levels=(99, 84, 0, 0), detune=2, vel=2, rate_scale=3),
        4: op(3, level=62, rates=(99, 64, 38, 60), levels=(99, 35, 0, 0), vel=4, rate_scale=3),
        5: op(1, level=50, rates=(99, 56, 36, 60), levels=(99, 50, 0, 0)),
        6: op(7, level=52, rates=(99, 74, 48, 60), levels=(99, 0, 0, 0), vel=5),
    }))

    # A harp: almost pure tone, a bright pluck that vanishes in a tenth of a
    # second, and a long ring that carries on after the key is let go.
    v.append(voice("SILK HARP", algorithm=8, feedback=2, ops={
        1: op(1, level=99, rates=(99, 42, 28, 46), levels=(99, 84, 0, 0), vel=2, rate_scale=2),
        2: op(2, level=60, rates=(99, 66, 38, 50), levels=(99, 30, 0, 0), vel=4, rate_scale=2),
        3: op(1, level=88, rates=(99, 44, 28, 46), levels=(99, 80, 0, 0), detune=2, vel=2, rate_scale=2),
        4: op(1, level=62, rates=(99, 60, 36, 50), levels=(99, 45, 0, 0), vel=3, rate_scale=2),
        5: op(4, level=56, rates=(99, 70, 40, 50), levels=(99, 20, 0, 0), vel=4, rate_scale=3),
        6: op(4, level=48, rates=(99, 70, 44, 50), levels=(99, 0, 0, 0), vel=3),
    }))

    # A clav. Modulating at 2x gives only odd harmonics, the hollow pulse of
    # a plucked string under a pickup; feedback adds the bite. It stops dead
    # on release.
    v.append(voice("CLAV BITE", algorithm=3, feedback=6, ops={
        1: op(1, level=99, rates=(99, 50, 34, 78), levels=(99, 90, 0, 0), vel=2, rate_scale=3),
        2: op(2, level=86, rates=(99, 52, 34, 78), levels=(99, 78, 0, 0), vel=3, rate_scale=3),
        3: op(4, level=62, rates=(99, 64, 38, 78), levels=(99, 40, 0, 0), vel=5),
        4: op(1, level=88, rates=(99, 50, 34, 78), levels=(99, 90, 0, 0), detune=-2, vel=2, rate_scale=3),
        5: op(3, level=82, rates=(99, 54, 34, 78), levels=(99, 72, 0, 0), vel=4, rate_scale=3),
        6: op(6, level=64, rates=(99, 60, 38, 78), levels=(99, 50, 0, 0), vel=5),
    }))

    # ---- Organs ----------------------------------------------------------

    # Six sine waves side by side, no modulation at all: a drawbar organ's
    # sub, fundamental, fifth, octave, twelfth and fifteenth. A touch of
    # feedback on the top one adds a little key click of harmonics.
    v.append(voice("DRAWBAR 6", algorithm=32, feedback=2, ops={
        1: op(0.5, level=95, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
        2: op(1, level=99, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
        3: op(1.5, level=88, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
        4: op(2, level=92, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
        5: op(3, level=80, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
        6: op(4, level=76, rates=(95, 99, 99, 82), levels=(99, 99, 99, 0)),
    }))

    # A rock organ with percussion and an overdriven top. The 3x carrier is
    # the percussion: it starts loud and fades out under the held note. Fast
    # vibrato and a little tremolo stand in for the spinning speaker.
    v.append(voice("ROCK ORGAN", algorithm=29, feedback=6,
                   lfo=lfo(speed=62, pitch=8, amp=14, wave="sine", sync=False, pitch_sens=2), ops={
        1: op(0.5, level=96, rates=(96, 99, 99, 80), levels=(99, 99, 99, 0), ams=1),
        2: op(1, level=99, rates=(96, 99, 99, 80), levels=(99, 99, 99, 0), ams=1),
        3: op(2, level=90, rates=(96, 99, 99, 80), levels=(99, 99, 99, 0), ams=2),
        4: op(2, level=64, rates=(96, 99, 99, 80), levels=(99, 99, 99, 0), vel=2),
        5: op(3, level=92, rates=(99, 52, 40, 80), levels=(99, 40, 0, 0), vel=2),
        6: op(1, level=72, rates=(96, 99, 99, 80), levels=(99, 99, 99, 0), vel=3),
    }))

    # A small chapel pipe organ: a principal chorus of octaves and a twelfth,
    # each pipe speaking a little late, with a breath of "chiff" on the
    # twelfth from a short high modulator.
    v.append(voice("CHAPEL PIP", algorithm=31, feedback=1, ops={
        1: op(1, level=99, rates=(64, 99, 99, 54), levels=(99, 99, 99, 0)),
        2: op(2, level=90, rates=(60, 99, 99, 54), levels=(99, 99, 99, 0), detune=1),
        3: op(4, level=80, rates=(56, 99, 99, 56), levels=(99, 99, 99, 0), detune=-1),
        4: op(8, level=64, rates=(52, 99, 99, 58), levels=(99, 99, 99, 0),
              scale=(72, 0, "-lin", 40, "-lin")),
        5: op(3, level=78, rates=(60, 99, 99, 56), levels=(99, 99, 99, 0)),
        6: op(5, level=66, rates=(99, 60, 40, 60), levels=(99, 30, 0, 0)),
    }))

    # ---- Percussion ------------------------------------------------------

    # A marimba bar. The carrier is a sine that fades in about a second; a 4x
    # modulator, gone almost at once, is the bar's bright first overtone, and
    # a 10x blip is the mallet.
    v.append(voice("WOOD MALLT", algorithm=5, feedback=0, ops={
        1: op(1, level=99, rates=(99, 44, 36, 50), levels=(99, 80, 0, 0), vel=2, rate_scale=3),
        2: op(4, level=70, rates=(99, 68, 44, 58), levels=(99, 20, 0, 0), vel=4, rate_scale=3),
        3: op(1, level=89, rates=(99, 46, 36, 50), levels=(99, 74, 0, 0), detune=1, vel=2, rate_scale=3),
        4: op(10, level=58, rates=(99, 78, 50, 60), levels=(99, 0, 0, 0), vel=5),
        5: op(4, level=62, rates=(99, 66, 44, 58), levels=(99, 20, 0, 0), vel=4, rate_scale=4),
        6: op(1, level=50, rates=(99, 70, 44, 58), levels=(99, 0, 0, 0)),
    }))

    # A slit log drum: hollow and a little out of tune with itself. The
    # modulators sit below and beside the note (0.71x, 1.41x) and the pitch
    # dips as it sounds.
    v.append(voice("HOLLOW LOG", algorithm=7, feedback=3, transpose=-12,
                   pitch_eg=pitch_eg(rates=(99, 64, 99, 99), levels=(56, 50, 50, 50)), ops={
        1: op(1, level=99, rates=(99, 46, 38, 52), levels=(99, 78, 0, 0), vel=2),
        2: op(1.41, level=72, rates=(99, 66, 42, 58), levels=(99, 30, 0, 0), vel=4),
        3: op(1, level=88, rates=(99, 48, 38, 52), levels=(99, 72, 0, 0), detune=-3, vel=2),
        4: op(0.71, level=70, rates=(99, 62, 40, 58), levels=(99, 40, 0, 0), vel=3),
        5: op(2.83, level=60, rates=(99, 72, 46, 58), levels=(99, 0, 0, 0), vel=4),
        6: op(5.6, level=54, rates=(99, 76, 50, 58), levels=(99, 0, 0, 0), vel=4),
    }))

    # A steel pan. The pan's note has strong octave and twelfth partials that
    # swell just after the strike; here modulators at 2x and 3x come up a
    # moment late and then relax, with slight detune for the shimmer.
    v.append(voice("STEEL PAN", algorithm=5, feedback=2, ops={
        1: op(1, level=99, rates=(99, 44, 30, 52), levels=(99, 80, 0, 0), vel=2, rate_scale=2),
        2: op(2, level=76, rates=(80, 50, 32, 52), levels=(99, 60, 0, 0), detune=1, vel=4, rate_scale=2),
        3: op(2, level=84, rates=(99, 48, 30, 52), levels=(99, 70, 0, 0), detune=-2, vel=2, rate_scale=2),
        4: op(3, level=70, rates=(76, 52, 32, 52), levels=(99, 50, 0, 0), vel=4, rate_scale=2),
        5: op(1, level=87, rates=(99, 46, 30, 52), levels=(99, 75, 0, 0), detune=2, vel=2, rate_scale=2),
        6: op(4.02, level=62, rates=(84, 56, 34, 52), levels=(99, 40, 0, 0), vel=4),
    }))

    # An electronic tom. The pitch envelope falls a few semitones as it
    # sounds; one stack with heavy feedback at odd ratios is the noisy skin
    # slap, and it lasts only a moment.
    v.append(voice("SYN TOM", algorithm=28, feedback=7, transpose=-12,
                   pitch_eg=pitch_eg(rates=(99, 52, 99, 99), levels=(72, 50, 50, 50)), ops={
        1: op(1, level=99, rates=(99, 44, 36, 50), levels=(99, 80, 0, 0), vel=2),
        2: op(1, level=64, rates=(99, 66, 40, 54), levels=(99, 30, 0, 0), vel=4),
        3: op(1.5, level=76, rates=(99, 72, 50, 60), levels=(99, 0, 0, 0), vel=3),
        4: op(3.7, level=80, rates=(99, 70, 50, 60), levels=(99, 0, 0, 0), vel=4),
        5: op(7.3, level=86, rates=(99, 70, 50, 60), levels=(99, 0, 0, 0), vel=3),
        6: op(0.5, level=80, rates=(99, 48, 38, 50), levels=(99, 65, 0, 0), vel=2),
    }))

    # ---- Strings ---------------------------------------------------------

    # A string section. A feedback 1:1 modulator makes the bowed sawtooth;
    # the second stack is detuned and an octave richer. Slow bow attack,
    # release like a hall, and a gentle shared vibrato.
    v.append(voice("STRING ENS", algorithm=2, feedback=6,
                   lfo=lfo(speed=33, delay=20, pitch=9, amp=8, wave="sine", sync=False, pitch_sens=2), ops={
        1: op(1, level=99, rates=(48, 36, 30, 44), levels=(99, 96, 92, 0), detune=-2, vel=1, ams=1),
        2: op(1, level=78, rates=(44, 34, 28, 44), levels=(99, 90, 84, 0), vel=2),
        3: op(1, level=86, rates=(46, 36, 30, 44), levels=(99, 96, 92, 0), detune=3, vel=1, ams=1),
        4: op(1, level=74, rates=(42, 34, 28, 44), levels=(99, 90, 82, 0), detune=-1, vel=2),
        5: op(2, level=62, rates=(40, 34, 28, 44), levels=(99, 85, 76, 0), detune=2, vel=3),
        6: op(3, level=50, rates=(40, 34, 28, 44), levels=(99, 80, 70, 0), vel=3,
              scale=(60, 0, "-lin", 30, "-lin")),
    }))

    # A solo cello. Like the section but one player: a single bright stack,
    # a body resonance from a quiet 2x carrier, and a wider vibrato that the
    # player adds only after the note is established.
    v.append(voice("SOLO CELLO", algorithm=3, feedback=6, transpose=-12,
                   lfo=lfo(speed=36, delay=40, pitch=18, wave="sine", pitch_sens=3), ops={
        1: op(1, level=99, rates=(52, 38, 30, 50), levels=(99, 96, 92, 0), vel=2),
        2: op(1, level=80, rates=(48, 36, 28, 50), levels=(99, 90, 84, 0), vel=3),
        3: op(1, level=76, rates=(50, 36, 28, 50), levels=(99, 88, 80, 0), vel=3),
        4: op(2, level=78, rates=(50, 38, 30, 50), levels=(99, 92, 85, 0), detune=1, vel=2),
        5: op(1, level=60, rates=(46, 36, 28, 50), levels=(99, 85, 78, 0), vel=2),
        6: op(5, level=46, rates=(60, 40, 28, 50), levels=(99, 60, 50, 0), vel=4),
    }))

    # ---- Leads -----------------------------------------------------------

    # A sawtooth lead that cuts. Full feedback on a 1:1 modulator is the saw;
    # a second branch an octave up thickens it, and a third at 3x gives the
    # attack a bite. Vibrato comes in late for held notes.
    v.append(voice("FB SAW LD", algorithm=16, feedback=7,
                   lfo=lfo(speed=38, delay=35, pitch=16, wave="triangle", pitch_sens=3), ops={
        1: op(1, level=99, rates=(92, 60, 40, 66), levels=(99, 96, 94, 0), vel=1),
        2: op(1, level=70, rates=(92, 50, 36, 66), levels=(99, 90, 85, 0), detune=2, vel=2),
        3: op(2, level=66, rates=(92, 50, 36, 66), levels=(99, 85, 80, 0), detune=-2, vel=2),
        4: op(2, level=58, rates=(92, 50, 36, 66), levels=(99, 80, 70, 0), vel=3),
        5: op(1, level=78, rates=(92, 50, 36, 66), levels=(99, 92, 88, 0), vel=3),
        6: op(1, level=82, rates=(92, 50, 36, 66), levels=(99, 92, 88, 0), vel=3),
    }))

    # Somebody whistling. A pure sine, an octave up, scooping up to the note
    # through the pitch envelope. The breath is a quiet fixed-frequency
    # carrier driven into noise by a fixed modulator at full feedback.
    v.append(voice("WHISTLE", algorithm=31, feedback=7, transpose=12,
                   lfo=lfo(speed=37, delay=30, pitch=14, wave="sine", pitch_sens=3),
                   pitch_eg=pitch_eg(rates=(99, 70, 99, 99), levels=(44, 50, 50, 50)), ops={
        1: op(1, level=99, rates=(64, 50, 36, 62), levels=(99, 97, 95, 0), vel=2),
        2: op(2, level=62, rates=(60, 50, 36, 62), levels=(99, 90, 85, 0), vel=3),
        3: op(3, level=44, rates=(60, 50, 36, 62), levels=(99, 85, 80, 0), vel=3),
        5: op(hz=2800, level=56, rates=(70, 46, 36, 62), levels=(99, 70, 60, 0), vel=2),
        6: op(hz=4100, level=99, rates=(99, 99, 99, 99), levels=(99, 99, 99, 0)),
    }))

    return v


# ---------------------------------------------------------------------------
# Packing and unpacking
# ---------------------------------------------------------------------------

def checksum(data):
    """Two's complement of the 7-bit sum of the data bytes."""
    return (-sum(data)) & 0x7F


def _name_bytes(name):
    return name.ljust(10)[:10].encode("ascii")


def pack_voice(vc):
    """One voice as the 128 packed bytes a bank holds."""
    out = bytearray()
    for o in reversed(vc["ops"]):  # operator 6 comes first
        out += bytes(o["rates"]) + bytes(o["levels"])
        out += bytes([
            o["break_point"], o["left_depth"], o["right_depth"],
            o["left_curve"] | (o["right_curve"] << 2),
            o["rate_scale"] | (o["detune"] << 3),
            o["ams"] | (o["vel"] << 2),
            o["level"],
            o["mode"] | (o["coarse"] << 1),
            o["fine"],
        ])
    pe, lf = vc["pitch_eg"], vc["lfo"]
    out += bytes(pe["rates"]) + bytes(pe["levels"])
    out += bytes([
        vc["algorithm"] - 1,
        vc["feedback"] | (vc["key_sync"] << 3),
        lf["speed"], lf["delay"], lf["pitch_depth"], lf["amp_depth"],
        lf["sync"] | (lf["wave"] << 1) | (lf["pitch_sens"] << 4),
        vc["transpose"],
    ])
    out += _name_bytes(vc["name"])
    assert len(out) == PACKED_SIZE
    assert max(out) < 0x80
    return bytes(out)


def unpack_voice(data):
    """The reverse of pack_voice."""
    if len(data) != PACKED_SIZE:
        raise ValueError("a packed voice is 128 bytes, got %d" % len(data))
    ops = []
    for i in range(6):
        b = data[i * 17:i * 17 + 17]
        ops.append({
            "rates": tuple(b[0:4]), "levels": tuple(b[4:8]),
            "break_point": b[8], "left_depth": b[9], "right_depth": b[10],
            "left_curve": b[11] & 3, "right_curve": (b[11] >> 2) & 3,
            "rate_scale": b[12] & 7, "detune": (b[12] >> 3) & 15,
            "ams": b[13] & 3, "vel": (b[13] >> 2) & 7,
            "level": b[14],
            "mode": b[15] & 1, "coarse": (b[15] >> 1) & 31,
            "fine": b[16],
        })
    ops.reverse()
    g = data[102:]
    return {
        "name": bytes(g[16:26]).decode("ascii").rstrip(),
        "algorithm": g[8] + 1,
        "feedback": g[9] & 7, "key_sync": (g[9] >> 3) & 1,
        "transpose": g[15],
        "lfo": {"speed": g[10], "delay": g[11], "pitch_depth": g[12],
                "amp_depth": g[13], "sync": g[14] & 1,
                "wave": (g[14] >> 1) & 7, "pitch_sens": (g[14] >> 4) & 7},
        "pitch_eg": {"rates": tuple(g[0:4]), "levels": tuple(g[4:8])},
        "ops": ops,
    }


def single_data(vc):
    """One voice as the 155 unpacked bytes of a single-voice dump."""
    out = bytearray()
    for o in reversed(vc["ops"]):
        out += bytes(o["rates"]) + bytes(o["levels"])
        out += bytes([
            o["break_point"], o["left_depth"], o["right_depth"],
            o["left_curve"], o["right_curve"], o["rate_scale"],
            o["ams"], o["vel"], o["level"],
            o["mode"], o["coarse"], o["fine"], o["detune"],
        ])
    pe, lf = vc["pitch_eg"], vc["lfo"]
    out += bytes(pe["rates"]) + bytes(pe["levels"])
    out += bytes([
        vc["algorithm"] - 1, vc["feedback"], vc["key_sync"],
        lf["speed"], lf["delay"], lf["pitch_depth"], lf["amp_depth"],
        lf["sync"], lf["wave"], lf["pitch_sens"],
        vc["transpose"],
    ])
    out += _name_bytes(vc["name"])
    assert len(out) == SINGLE_SIZE
    return bytes(out)


def unpack_single_data(data):
    """The reverse of single_data."""
    if len(data) != SINGLE_SIZE:
        raise ValueError("a single voice is 155 bytes, got %d" % len(data))
    ops = []
    for i in range(6):
        b = data[i * 21:i * 21 + 21]
        ops.append({
            "rates": tuple(b[0:4]), "levels": tuple(b[4:8]),
            "break_point": b[8], "left_depth": b[9], "right_depth": b[10],
            "left_curve": b[11], "right_curve": b[12], "rate_scale": b[13],
            "ams": b[14], "vel": b[15], "level": b[16],
            "mode": b[17], "coarse": b[18], "fine": b[19], "detune": b[20],
        })
    ops.reverse()
    g = data[126:]
    return {
        "name": bytes(g[19:29]).decode("ascii").rstrip(),
        "algorithm": g[8] + 1, "feedback": g[9], "key_sync": g[10],
        "transpose": g[18],
        "lfo": {"speed": g[11], "delay": g[12], "pitch_depth": g[13],
                "amp_depth": g[14], "sync": g[15], "wave": g[16],
                "pitch_sens": g[17]},
        "pitch_eg": {"rates": tuple(g[0:4]), "levels": tuple(g[4:8])},
        "ops": ops,
    }


def pack_bank(voices):
    """32 voices as the 4104-byte bulk-dump SysEx message."""
    if len(voices) != VOICES_PER_BANK:
        raise ValueError("a bank is 32 voices, got %d" % len(voices))
    data = b"".join(pack_voice(vc) for vc in voices)
    msg = BANK_HEADER + data + bytes([checksum(data), 0xF7])
    assert len(msg) == BANK_SYSEX_SIZE
    return msg


def unpack_bank(msg):
    """The 32 voices in a bulk-dump SysEx message. Checks the checksum."""
    if len(msg) != BANK_SYSEX_SIZE:
        raise ValueError("a bank dump is 4104 bytes, got %d" % len(msg))
    if msg[:6] != BANK_HEADER or msg[-1] != 0xF7:
        raise ValueError("not a 32-voice bulk dump")
    data = msg[6:-2]
    if checksum(data) != msg[-2]:
        raise ValueError("bad checksum")
    return [unpack_voice(data[i * PACKED_SIZE:(i + 1) * PACKED_SIZE])
            for i in range(VOICES_PER_BANK)]


def pack_single(vc):
    """One voice as the 163-byte single-voice SysEx message."""
    data = single_data(vc)
    msg = SINGLE_HEADER + data + bytes([checksum(data), 0xF7])
    assert len(msg) == SINGLE_SYSEX_SIZE
    return msg


def unpack_single(msg):
    """The voice in a single-voice SysEx message. Checks the checksum."""
    if len(msg) != SINGLE_SYSEX_SIZE:
        raise ValueError("a single-voice dump is 163 bytes, got %d" % len(msg))
    if msg[:6] != SINGLE_HEADER or msg[-1] != 0xF7:
        raise ValueError("not a single-voice dump")
    data = msg[6:-2]
    if checksum(data) != msg[-2]:
        raise ValueError("bad checksum")
    return unpack_single_data(data)


def file_name(name):
    """A voice name as a file name stem: 'TINE DAWN' -> 'tine_dawn'."""
    return "".join(c if c.isalnum() else "_" for c in name.strip().lower())


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_out = os.path.join(os.path.dirname(here), "patches", "fmsynth-01.syx")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=default_out, help="the bank file to write")
    ap.add_argument("--singles", metavar="DIR",
                    help="also write each voice as NN_name.syx in DIR")
    ap.add_argument("--list", action="store_true", help="print the names and stop")
    a = ap.parse_args()

    voices = bank()
    if a.list:
        for i, vc in enumerate(voices, 1):
            print("%2d  %s" % (i, vc["name"]))
        return
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "wb") as f:
        f.write(pack_bank(voices))
    print("wrote %s (%d voices)" % (a.out, len(voices)))
    if a.singles:
        os.makedirs(a.singles, exist_ok=True)
        for i, vc in enumerate(voices, 1):
            path = os.path.join(a.singles, "%02d_%s.syx" % (i, file_name(vc["name"])))
            with open(path, "wb") as f:
                f.write(pack_single(vc))
        print("wrote %d single voices to %s" % (len(voices), a.singles))


if __name__ == "__main__":
    main()
