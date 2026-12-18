# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Synth Station's voice cap with keys held through a load that comes and goes.

    python tests/synthstation_held_cap_check.py
    micropython tests/synthstation_held_cap_check.py

Runs on CPython and on unix MicroPython with ``apps/`` on the path, and needs
neither LVGL nor audiodsp. A synth holds a four-note chord while a stand-in
output adds the cost of a drum machine on top of its voices, and the governor
reads once every 50 ms, as the app's fill timer has it do. A second rig has
the cost of a board playing over Bluetooth, where one voice alone already
takes two thirds of a block. A cut takes the
voices above the cap, as a voice pool does, and a key the cut took sounds
again when the cap gives a voice back. Prints what it measured, then
``RESULT OK``, or ``FAIL`` lines and exit status 1.
"""

import sys


class _Lvgl:
    """Enough of ``lvgl`` for the app's modules to import."""


try:
    import lvgl  # noqa: F401
except ImportError:
    sys.modules["lvgl"] = _Lvgl()

from synthstation.station import Station  # noqa: E402

BLOCK_US = 2666
IDLE_US = 1005
PER_VOICE_US = 250
READ_S = 0.05
CHORD = (48, 55, 60, 64)

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL", what)


class Pool:
    """A pool: the cap cuts the voices above it; a note takes a free voice
    below the cap, or the oldest."""

    def __init__(self, voices):
        self.max = voices
        self.state = [0] * voices
        self.pitch = [0] * voices
        self.age = [0] * voices
        self.count = voices
        self.clock = 0
        self.cuts = 0

    def sounding(self):
        return self.max - self.state.count(0)

    def set_count(self, count):
        for v in range(count, self.count):
            if self.state[v]:
                self.state[v] = 0
                self.cuts += 1
        self.count = count

    def note_on(self, note):
        self.clock += 1
        free = [v for v in range(self.count) if not self.state[v]]
        if free:
            v = free[0]
        else:
            v = min(range(self.count), key=lambda i: self.age[i])
            self.cuts += 1
        self.state[v] = 1
        self.pitch[v] = note
        self.age[v] = self.clock


class Instrument:
    def __init__(self, voices):
        self.voice_pool = Pool(voices)

    @property
    def voices(self):
        return self.voice_pool.count

    @voices.setter
    def voices(self, count):
        self.voice_pool.set_count(count)


class Adapter:
    def __init__(self, inst, played):
        self.instrument = inst
        self.played = played

    def note_on(self, note, velocity):
        self.played.append(note)
        self.instrument.voice_pool.note_on(note)


class Part:
    def __init__(self, voices):
        self.played = []
        self.adapter = Adapter(Instrument(voices), self.played)
        self.most = voices
        self.down = {}


class Output:
    def __init__(self, rig):
        self.rig = rig

    def pull_us(self):
        return self.rig.cost

    def block_us(self):
        return self.rig.block


class Rig(Station):
    """A Station with only what the governor touches, and one synth playing."""

    def __init__(self, held, block=BLOCK_US, idle=IDLE_US, first=0, per=PER_VOICE_US, jitter=0):
        self.jitter = jitter
        self.block = block
        self.idle = idle
        self.first = first
        self.per = per
        self.part = Part(8)
        self.output = Output(self)
        self._playing = (self.part,)
        self._settle = 0
        self._cap = None
        self._idle_us = idle
        self._played = 0
        self._fitted = 0
        self._raised = False
        self._step = None
        self._costs = None
        self._refused = None
        self._calm = 0
        self._wait = 40
        self._tried = None
        self._trial = 0
        self._mix = None
        self.cost = idle
        self.reads = 0
        self.events = []
        self.pool = self.part.adapter.instrument.voice_pool
        for note in held:
            self.part.down[note] = 100
            self.pool.note_on(note)
        self.pool.cuts = 0

    def read(self, extra=0):
        """One governor read under *extra* us of drums; True when it cut a key."""
        pool = self.pool
        n = pool.sounding()
        self.cost = self.idle + (self.first if n else 0) + self.per * n + extra
        if self.jitter:
            # The board's reads wander by a few hundred us from one to the next.
            self.cost += self.jitter * ((self.reads * 7) % 11 - 5) // 5
        before = pool.cuts
        self._govern()
        self._played = 0  # the fills between two reads render a new note
        self.reads += 1
        if pool.cuts > before:
            self.events.append(self.reads)

    def sounds(self):
        pool = self.pool
        return sorted(pool.pitch[v] for v in range(pool.max) if pool.state[v])


def minutes(reads):
    return reads * READ_S / 60


def a2dp_rig():
    """A board playing over Bluetooth, from what an ESP32-S31 read doing it.

    The block is 5333 us and the budget 4533. Nothing sounding costs 300, one
    Tonewheel3 voice about 3700 and three about 4200, so one voice alone is 70%
    of the block: above any fixed share of the budget a calm load could be,
    with room for three more voices under it. Four voices (4450) just fit.
    Each read wanders by up to 500 us, as the board's do, so a run of reads
    with room in a row is rare. The drum machine adds 3500 to 5000 on top.
    """
    return Rig(CHORD, block=5333, idle=300, first=3150, per=250, jitter=500)


def a2dp_check():
    rig = a2dp_rig()
    for _ in range(40):
        rig.read()
    check(len(rig.sounds()) == 4, "over Bluetooth the chord fits with the drums off (%r)" % (rig.sounds(),))

    # Drums for 60 s, with the load swinging as the pattern does.
    for i in range(1200):
        rig.read(3500 + 1500 * (i % 8 < 3))
    check(len(rig.sounds()) < len(CHORD), "the drums thin the chord (%r)" % (rig.sounds(),))
    cuts = len(rig.events)
    check(cuts <= 6, "a minute of drums cuts a few times, not at every calm (%d cut events)" % cuts)

    # The drums stop with every key still held.
    for _ in range(40):
        rig.read()
    low = rig.pool.count
    for _ in range(400):
        rig.read()
    check(len(rig.sounds()) == 4 and low < 4, "the cap climbs back while keys are held (%r, from %d)" % (rig.sounds(), low))
    check(len(rig.part.played) == len(set(rig.part.played)), "each cut key sounds again once (%r)" % (rig.part.played,))
    print("Bluetooth: %d cut events in 60 s of drums, then back to %d voices from %d" % (cuts, rig.pool.count, low))

    # Drums on and off every four seconds: tried less each time.
    rig = a2dp_rig()
    reads = 0
    for _ in range(34):
        for extra, count in ((0, 80), (3500, 80)):
            for _ in range(count):
                rig.read(extra)
                reads += 1
    events = sorted(set(rig.events))
    rate = len(events) / minutes(reads)
    check(1 < len(events) and rate < 2, "over Bluetooth a load that keeps coming back is tried less each time (%.1f a minute)" % rate)
    print("Bluetooth, 4 s quiet, 4 s drums, %.1f min: %d cut events (%.1f a minute)" % (minutes(reads), len(events), rate))


def main():
    # A spike, then quiet, with the chord held throughout.
    rig = Rig(CHORD)
    for _ in range(10):
        rig.read()
    check(rig.sounds() == list(CHORD), "the chord sounds before the spike (%r)" % (rig.sounds(),))
    for _ in range(40):
        rig.read(1200)
    check(len(rig.sounds()) < len(CHORD), "the spike thins the chord (%r)" % (rig.sounds(),))
    low = rig.pool.count
    for _ in range(30):
        rig.read()
    check(rig.pool.count == low, "the cap waits out the calm first (%d, was %d)" % (rig.pool.count, low))
    for _ in range(200):
        rig.read()
    check(rig.sounds() == list(CHORD), "the cap climbs back and every held key sounds (%r)" % (rig.sounds(),))
    check(sorted(rig.part.played) == [55, 60, 64], "each cut key sounded once (%r)" % (rig.part.played,))
    print("spike, then quiet: cut at read %r, back to %d voices after %d quiet reads" % (
        rig.events, rig.pool.count, 230))

    # A load that stays over budget: cut once, then left alone.
    rig = Rig(CHORD)
    for _ in range(2400):
        rig.read(1200)
    check(len(rig.events) <= 2 and rig.events[-1] < 100, "a steady overload isn't retried (cuts at %r)" % (rig.events,))
    print("steady overload, 2 min: %d cut events (%.1f a minute)" % (len(rig.events), len(rig.events) / minutes(2400)))

    # Four seconds quiet, four over budget, again and again: each try goes over
    # and doubles the wait. Trying at every calm would cut about 15 a minute.
    rig = Rig(CHORD)
    reads = 0
    for _ in range(34):
        for extra, count in ((0, 80), (1500, 80)):
            for _ in range(count):
                rig.read(extra)
                reads += 1
    events = sorted(set(rig.events))
    rate = len(events) / minutes(reads)
    check(1 < len(events) and rate < 2, "a load that keeps coming back is tried less each time (%.1f a minute)" % rate)
    print("4 s quiet, 4 s overload, %.1f min: %d cut events (%.1f a minute)" % (minutes(reads), len(events), rate))

    # A key that's up isn't sounded again.
    rig = Rig(CHORD)
    for _ in range(40):
        rig.read(1200)
    rig.part.down.clear()
    for _ in range(300):
        rig.read()
    check(rig.part.played == [], "keys that came up stay silent (%r)" % (rig.part.played,))

    a2dp_check()

    if failures:
        print("%d failed" % len(failures))
        sys.exit(1)
    print("RESULT OK")


main()
