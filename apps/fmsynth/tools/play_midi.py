# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a short test phrase into a MIDI port, so fmsynth plays with nobody at a keyboard.

    python tools/play_midi.py                      # into the loopback port
    python tools/play_midi.py --port "DMK" --log phrase.json
    python tools/play_midi.py --channel 5          # on MIDI channel 5
    python tools/play_midi.py --list

Start fmsynth first: it listens on every MIDI input the computer has. On
Windows, ``python -m midiports.loopback`` makes the loopback port this sends
to (what goes into its output comes out of its input).

The phrase, about 37 seconds, uses everything fmsynth takes from MIDI:

1. four notes of rising velocity, then a four-note chord, on slot 1;
2. a held note bent up and back down, then the same note with the mod
   wheel raised and lowered, on slot 32;
3. three short notes held on by the sustain pedal, on slot 1;
4. one note on each of six other slots, chosen by program change;
5. the bank as system exclusive with its 32 voices in reverse order, a
   note on what is now slot 1, then the bank again the right way round;
6. one note held while the slot changes twice and the bank arrives again.

``--log FILE`` writes each message and when it went (seconds from the first)
as JSON, for checking a recording against. Needs ``midiports``.
"""

import argparse
import json
import os
import sys
import time

#: The MIDI channel everything is sent on, counted from 0.
CHANNEL = 0
#: The slots visited by program change in part 4, counted from 0.
TOUR = (4, 8, 12, 21, 26, 30)
#: The slot the bend and mod wheel are played on: a plain, steady voice.
STEADY_SLOT = 31

BANK_SIZE = 4104
VOICE_SIZE = 128
HEADER = 6


def reversed_bank(bank):
    """*bank* (4104 bytes) with its 32 voices in reverse order and a fresh checksum."""
    voices = [bank[HEADER + i * VOICE_SIZE:HEADER + (i + 1) * VOICE_SIZE] for i in range(32)]
    body = b"".join(reversed(voices))
    checksum = (-sum(body)) & 0x7F
    return bytes(bank[:HEADER]) + body + bytes((checksum, 0xF7))


class Phrase:
    """The messages of the phrase, each with the time it is due."""

    def __init__(self):
        self.events = []  # (seconds, bytes, what)
        self.now = 0.0

    def at(self, data, **what):
        self.events.append((self.now, bytes(data), what))

    def wait(self, seconds):
        self.now += seconds

    def note(self, note, velocity, seconds, gap=0.25, part=""):
        self.at((0x90 | CHANNEL, note, velocity), kind="note_on", note=note, velocity=velocity, part=part)
        self.wait(seconds)
        self.at((0x80 | CHANNEL, note, 0), kind="note_off", note=note, part=part)
        self.wait(gap)

    def program(self, slot):
        self.at((0xC0 | CHANNEL, slot), kind="program", slot=slot)
        self.wait(0.15)

    def control(self, controller, value):
        self.at((0xB0 | CHANNEL, controller, value), kind="control", controller=controller, value=value)

    def bend(self, value):
        """*value* is -8192 to 8191."""
        raw = value + 8192
        self.at((0xE0 | CHANNEL, raw & 0x7F, raw >> 7), kind="bend", value=value)


def build(bank):
    p = Phrase()
    # 1. Velocity, then a chord.
    p.program(0)
    for note, velocity in ((60, 30), (64, 60), (67, 95), (72, 127)):
        p.note(note, velocity, 0.6, part="velocity")
    for note in (48, 52, 55, 60):
        p.at((0x90 | CHANNEL, note, 90), kind="note_on", note=note, velocity=90, part="chord")
    p.wait(1.5)
    for note in (48, 52, 55, 60):
        p.at((0x80 | CHANNEL, note, 0), kind="note_off", note=note, part="chord")
    p.wait(1.0)
    # 2. Pitch bend and the mod wheel on a steady voice.
    p.program(STEADY_SLOT)
    p.at((0x90 | CHANNEL, 69, 100), kind="note_on", note=69, velocity=100, part="bend")
    p.wait(0.8)
    for step in range(1, 21):       # up over half a second
        p.bend(min(8191, step * 8192 // 20))
        p.wait(0.025)
    p.wait(0.5)
    for step in range(19, -21, -1):  # down through the centre to the bottom
        p.bend(max(-8192, step * 8192 // 20))
        p.wait(0.025)
    p.wait(0.5)
    p.bend(0)
    p.wait(0.5)
    p.at((0x80 | CHANNEL, 69, 0), kind="note_off", note=69, part="bend")
    p.wait(0.6)
    p.at((0x90 | CHANNEL, 69, 100), kind="note_on", note=69, velocity=100, part="mod")
    p.wait(0.8)
    for value in range(0, 128, 8):
        p.control(1, value)
        p.wait(0.03)
    p.control(1, 127)
    p.wait(1.2)
    p.control(1, 0)
    p.wait(0.6)
    p.at((0x80 | CHANNEL, 69, 0), kind="note_off", note=69, part="mod")
    p.wait(0.6)
    # 3. The sustain pedal holds three short notes.
    p.program(0)
    p.control(64, 127)
    p.wait(0.1)
    for note in (60, 64, 67):
        p.note(note, 90, 0.12, gap=0.28, part="sustain")
    p.wait(1.5)
    p.control(64, 0)
    p.wait(1.0)
    # 4. A note on each of six other slots.
    for slot in TOUR:
        p.program(slot)
        p.note(57, 100, 0.9, gap=0.5, part="tour")
    # 5. The bank back to front, a note, then the bank as it was.
    p.at(reversed_bank(bank), kind="sysex", what="reversed bank")
    p.wait(1.5)
    p.program(0)
    p.note(57, 100, 0.9, gap=0.5, part="reversed")
    p.at(bank, kind="sysex", what="bank")
    p.wait(1.5)
    p.program(0)
    p.note(57, 100, 0.9, gap=0.5, part="restored")
    # 6. A note held while the slot changes and a bank arrives: it must not falter.
    p.program(STEADY_SLOT)
    p.at((0x90 | CHANNEL, 69, 100), kind="note_on", note=69, velocity=100, part="held")
    p.wait(0.7)
    p.program(TOUR[2])
    p.wait(0.6)
    p.at(bank, kind="sysex", what="bank")
    p.wait(1.2)
    p.program(0)
    p.wait(0.5)
    p.at((0x80 | CHANNEL, 69, 0), kind="note_off", note=69, part="held")
    p.wait(0.3)
    return p.events


def default_bank():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(here), "patches", "fmsynth-01.syx")


def backend():
    if sys.platform.startswith("win"):
        from midiports import windows as found
    elif sys.platform.startswith("linux"):
        from midiports import linux as found
    else:
        raise SystemExit("play_midi: no MIDI ports on %s" % sys.platform)
    return found


def main():
    import midiports

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", default=midiports.LOOPBACK,
                        help="part of the output port's name (default: %(default)s)")
    parser.add_argument("--bank", default=default_bank(), help="the 4104-byte bank sent as system exclusive")
    parser.add_argument("--log", help="write what was sent, and when, to this JSON file")
    parser.add_argument("--channel", type=int, default=1, help="the MIDI channel to send on, 1 to 16 (default 1)")
    parser.add_argument("--list", action="store_true", help="list the MIDI ports and stop")
    args = parser.parse_args()
    if not 1 <= args.channel <= 16:
        raise SystemExit("play_midi: --channel is 1 to 16")
    global CHANNEL
    CHANNEL = args.channel - 1

    ports = backend()
    if args.list:
        for info in ports.available():
            print(info.direction, info.name)
        return 0
    with open(args.bank, "rb") as f:
        bank = f.read()
    if len(bank) != BANK_SIZE:
        raise SystemExit("play_midi: %s is %d bytes, not a %d-byte bank" % (args.bank, len(bank), BANK_SIZE))
    events = build(bank)
    midi_in, midi_out = ports.ports(args.port)
    if midi_in is not None:
        midi_in.close()
    if midi_out is None:
        raise SystemExit("play_midi: no MIDI output named like %r" % (args.port,))
    sent = []
    start = time.perf_counter()
    wall = time.time()
    try:
        for due, data, what in events:
            delay = due - (time.perf_counter() - start)
            if delay > 0:
                time.sleep(delay)
            midi_out.write(data)
            entry = {"t": round(time.perf_counter() - start, 4), "hex": data.hex()}
            entry.update(what)
            sent.append(entry)
    finally:
        # Leave nothing sounding, whatever stopped the phrase.
        midi_out.write(bytes((0xB0 | CHANNEL, 64, 0, 0xB0 | CHANNEL, 123, 0, 0xE0 | CHANNEL, 0, 64,
                              0xB0 | CHANNEL, 1, 0)))
        midi_out.close()
    print("play_midi: sent %d messages in %.1f s to %r" % (len(sent), sent[-1]["t"], args.port))
    if args.log:
        with open(args.log, "w") as f:
            json.dump({"started": wall, "port": args.port, "channel": args.channel, "events": sent}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
