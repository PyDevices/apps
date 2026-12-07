# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a phrase into a board's fmsynth over BLE-MIDI from this computer.

Runs under Windows Python with bleak, bledev on PYTHONPATH:

    PYTHONPATH=<omnipython>/lib python.exe ble_phrase.py [NAME] [--fast]
        [--channel N] [--short] [--program N] [--sysex FILE]

On the board, choose "Paired device over Bluetooth" for MIDI in in
Connections and open fmsynth: the board advertises under its own name, which
is NAME (the first BLE-MIDI device found when it's left out). The phrase: a
scale at rising velocities, a held chord, pitch bend up and back, the mod
wheel up and down, the sustain pedal over a broken chord, and program
changes between voices. ``--short`` plays 9 seconds instead: C4 E4 G4 C5
twice and a C major chord, on whatever voice is chosen or on voice
``--program`` (1 to 32), for a recording whose pitches are easy to find. ``--channel`` picks the MIDI channel, 1 to
16 (1 when left out). ``--sysex`` sends a file, a bank or a voice, as system
exclusive first. ``--fast`` asks Windows for its shortest connection
interval.

With ``ble_echo_board.py`` loaded on the board, every note-on comes back
once the app has played it; the round trips are the note-to-engine latency,
printed at the end (one way is half).
"""

import asyncio
import sys
import time

import bledev.bleak
import bledev.midi as midi



def _option(name, default=None):
    """The word after *name* on the command line, taken out of it."""
    if name not in sys.argv:
        return default
    at = sys.argv.index(name)
    value = sys.argv[at + 1]
    del sys.argv[at:at + 2]
    return value


CHANNEL = int(_option("--channel", "1"))
SYSEX = _option("--sysex")
PROGRAM = _option("--program")
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
NAME = ARGS[0] if ARGS else None
FAST = "--fast" in sys.argv
SHORT = "--short" in sys.argv
if not 1 <= CHANNEL <= 16:
    raise SystemExit("--channel is 1 to 16")


def now_ms():
    return time.perf_counter() * 1000


class Phrase:
    def __init__(self, port, channel=1):
        self.port = port
        self.ch = channel - 1
        self.sent = {}
        self.trips = []
        self.count = 0

    def _send(self, *message):
        self.count += 1
        self.port.send(bytes(message))

    def on(self, note, vel):
        self.sent[note] = now_ms()
        self._send(0x90 | self.ch, note, vel)

    def off(self, note):
        self._send(0x80 | self.ch, note, 0)

    def cc(self, num, val):
        self._send(0xB0 | self.ch, num, val)

    def bend(self, value):
        self._send(0xE0 | self.ch, value & 0x7F, value >> 7)

    def program(self, n):
        self._send(0xC0 | self.ch, n)

    async def echoes(self):
        while True:
            try:
                _ts, m = await self.port.receive()
            except Exception:
                return
            t = self.sent.pop(m[1], None) if len(m) == 3 else None
            if t is not None:
                self.trips.append(now_ms() - t)


async def play(p):
    w = asyncio.sleep
    print("program 12 (BRASS SWEL)")
    p.program(12)
    await w(0.3)
    print("scale, velocities 30 to 127")
    for i, n in enumerate((60, 62, 64, 65, 67, 69, 71, 72)):
        p.on(n, 30 + i * 13)
        await w(0.25)
        p.off(n)
        await w(0.05)
    print("chord C E G Bb D, held, bend up two semitones and back")
    for n in (48, 52, 55, 58, 62):
        p.on(n, 100)
    await w(0.8)
    for v in range(8192, 16384, 512):
        p.bend(v)
        await w(0.02)
    p.bend(16383)
    await w(0.4)
    for v in range(16383, 8191, -512):
        p.bend(v)
        await w(0.02)
    p.bend(8192)
    print("mod wheel up and down")
    for v in range(0, 128, 8):
        p.cc(1, v)
        await w(0.05)
    await w(0.6)
    for v in range(127, -1, -8):
        p.cc(1, v)
        await w(0.05)
    p.cc(1, 0)
    for n in (48, 52, 55, 58, 62):
        p.off(n)
    await w(0.5)
    print("program 0 (TINE DAWN), sustain over a broken chord")
    p.program(0)
    await w(0.3)
    p.cc(64, 127)
    for n in (57, 60, 64, 67, 72, 76):
        p.on(n, 90)
        await w(0.18)
        p.off(n)
    await w(1.5)
    p.cc(64, 0)
    await w(1.0)
    print("program 8 (TOWER BELL), single notes")
    p.program(8)
    await w(0.3)
    for n in (72, 67, 64, 60):
        p.on(n, 110)
        await w(0.5)
        p.off(n)
    await w(2.0)
    print("timed notes: 100 single notes")
    p.program(0)
    for i in range(100):
        n = 48 + (i * 7) % 36
        p.on(n, 80)
        await w(0.06 + (i % 7) * 0.01)
        p.off(n)
        await w(0.02)
    await w(1.0)
    p.cc(123, 0)


async def play_short(p):
    w = asyncio.sleep
    if PROGRAM:
        print("program", PROGRAM)
        p.program(int(PROGRAM) - 1)
        await w(0.3)
    print("C4 E4 G4 C5 twice, then a C major chord")
    for n in (60, 64, 67, 72, 60, 64, 67, 72):
        p.on(n, 110)
        await w(0.45)
        p.off(n)
        await w(0.1)
    for n in (60, 64, 67):
        p.on(n, 110)
    await w(2.0)
    for n in (60, 64, 67):
        p.off(n)
    await w(1.5)


async def main():
    ble = bledev.bleak.BleakBLE()
    opts = {"priority": "throughput"} if FAST else {}
    port = await midi.connect(ble, name=NAME, timeout_ms=20000, **opts)
    print("connected to", NAME, "fast" if FAST else "Windows' default interval", "channel", CHANNEL)
    p = Phrase(port, CHANNEL)
    task = asyncio.create_task(p.echoes())
    try:
        if SYSEX:
            with open(SYSEX, "rb") as f:
                data = f.read()
            print("system exclusive,", len(data), "bytes")
            port.send(data)
            await port.drain()
            await asyncio.sleep(1.5)
        await (play_short(p) if SHORT else play(p))
        await port.drain()
        await asyncio.sleep(0.5)
    finally:
        await port.aclose()
        task.cancel()
    t = sorted(p.trips)
    if t:
        def pct(q):
            return t[min(len(t) - 1, int(q * len(t)))]
        print("round trips n=%d median %.1f ms p90 %.1f p99 %.1f max %.1f (one way is half)" % (
            len(t), pct(0.5), pct(0.9), pct(0.99), t[-1]))
    else:
        print("no note came back: the board isn't echoing (ble_echo_board.py)")
    print("sent", p.count, "messages")
    print("dropped", port.dropped, "decode errors", port.decode_errors)


asyncio.run(main())
