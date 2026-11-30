# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The voice and the bank keep their bytes, and every parameter lands at its offset.

Run with `python -m unittest tests.test_voice` from the folder root, or with
pytest. The offsets below are written out from the format, not read from
`fmsynth.voice`, so a slip in its tables fails here.
"""

import os
import sys
import tempfile
import unittest

# The apps folder, which holds the fmsynth package.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fmsynth.voice import Bank, Voice, checksum, note_name, op_offset  # noqa: E402

BANK_FILE = os.path.join(ROOT, "fmsynth", "patches", "fmsynth-01.syx")

# name, offset inside the operator's 21 bytes, highest value
OP = [
    ("rate1", 0, 99), ("rate2", 1, 99), ("rate3", 2, 99), ("rate4", 3, 99),
    ("level1", 4, 99), ("level2", 5, 99), ("level3", 6, 99), ("level4", 7, 99),
    ("break_point", 8, 99), ("left_depth", 9, 99), ("right_depth", 10, 99),
    ("left_curve", 11, 3), ("right_curve", 12, 3), ("rate_scale", 13, 7),
    ("amp_mod", 14, 3), ("velocity", 15, 7), ("level", 16, 99), ("fixed", 17, 1),
    ("coarse", 18, 31), ("fine", 19, 99), ("detune", 20, 14),
]
# Operator 6 is stored first and operator 1 last.
OP_START = {6: 0, 5: 21, 4: 42, 3: 63, 2: 84, 1: 105}
VOICE = [
    ("pitch_rate1", 126, 99), ("pitch_rate2", 127, 99), ("pitch_rate3", 128, 99),
    ("pitch_rate4", 129, 99), ("pitch_level1", 130, 99), ("pitch_level2", 131, 99),
    ("pitch_level3", 132, 99), ("pitch_level4", 133, 99), ("algorithm", 134, 31),
    ("feedback", 135, 7), ("key_sync", 136, 1), ("lfo_speed", 137, 99),
    ("lfo_delay", 138, 99), ("lfo_pitch_depth", 139, 99), ("lfo_amp_depth", 140, 99),
    ("lfo_sync", 141, 1), ("lfo_wave", 142, 5), ("lfo_pitch_sens", 143, 7),
    ("transpose", 144, 48),
]


def busy_voice(seed):
    """A voice with every parameter at a different, legal value."""
    voice = Voice()
    n = seed
    for number in range(1, 7):
        for name, _offset, top in OP:
            n = (n * 31 + 7) % 1009
            voice.op(number).set(name, n % (top + 1))
    for name, _offset, top in VOICE:
        n = (n * 31 + 7) % 1009
        voice.set(name, n % (top + 1))
    voice.name = "VOICE %d" % seed
    return voice


class OffsetTest(unittest.TestCase):
    def test_tables_cover_all_145_parameters(self):
        self.assertEqual(6 * len(OP) + len(VOICE), 145)
        self.assertEqual(sorted(OP_START), [1, 2, 3, 4, 5, 6])
        for number, start in OP_START.items():
            self.assertEqual(op_offset(number), start)

    def test_every_operator_edit_changes_only_its_byte(self):
        for number in range(1, 7):
            for name, offset, top in OP:
                for value in (0, top):
                    voice = Voice()
                    before = voice.to_bytes()
                    voice.op(number).set(name, value)
                    after = voice.to_bytes()
                    at = OP_START[number] + offset
                    self.assertEqual(after[at], value, (number, name))
                    self.assertEqual(voice.op(number).get(name), value)
                    self.assertEqual(voice.op(number).offset(name), at)
                    changed = [i for i in range(155) if before[i] != after[i]]
                    self.assertIn(changed, ([], [at]), (number, name, value))

    def test_every_voice_edit_changes_only_its_byte(self):
        for name, offset, top in VOICE:
            for value in (0, top):
                voice = Voice()
                before = voice.to_bytes()
                voice.set(name, value)
                after = voice.to_bytes()
                self.assertEqual(after[offset], value, name)
                self.assertEqual(voice.get(name), value)
                self.assertEqual(Voice.offset(name), offset)
                changed = [i for i in range(155) if before[i] != after[i]]
                self.assertIn(changed, ([], [offset]), (name, value))

    def test_a_value_past_its_range_is_refused(self):
        voice = Voice()
        for name, _offset, top in OP:
            with self.assertRaises(ValueError):
                voice.op(3).set(name, top + 1)
            with self.assertRaises(ValueError):
                voice.op(3).set(name, -1)
        for name, _offset, top in VOICE:
            with self.assertRaises(ValueError):
                voice.set(name, top + 1)
        self.assertEqual(voice, Voice())

    def test_name(self):
        voice = Voice()
        voice.name = "BELL"
        self.assertEqual(voice.to_bytes()[145:155], b"BELL      ")
        self.assertEqual(voice.name, "BELL")
        with self.assertRaises(ValueError):
            voice.name = "ELEVEN CHAR"
        with self.assertRaises(ValueError):
            voice.name = "café"

    def test_init_voice(self):
        data = Voice().to_bytes()
        self.assertEqual(len(data), 155)
        self.assertEqual(data[145:155], b"INIT VOICE")
        self.assertEqual(data[105 + 16], 99)  # operator 1 is heard
        for number in (2, 3, 4, 5, 6):
            self.assertEqual(data[OP_START[number] + 16], 0)
        self.assertEqual(data[134], 0)
        self.assertEqual(data[144], 24)

    def test_readouts(self):
        self.assertEqual(note_name(39), "C3")
        self.assertEqual(note_name(0), "A-1")
        voice = Voice()
        op = voice.op(1)
        self.assertEqual(op.frequency_text(), "x1.00")
        op.set("coarse", 0)
        op.set("fine", 50)
        self.assertEqual(op.frequency_text(), "x0.75")
        op.set("fixed", 1)
        op.set("coarse", 2)
        op.set("fine", 0)
        self.assertEqual(op.frequency_text(), "100.0Hz")


class RoundTripTest(unittest.TestCase):
    def test_voice_bytes(self):
        for seed in range(1, 40):
            voice = busy_voice(seed)
            data = voice.to_bytes()
            self.assertEqual(len(data), 155)
            again = Voice.from_bytes(data)
            self.assertEqual(again, voice)
            self.assertEqual(again.to_bytes(), data)

    def test_from_bytes_brings_wild_values_into_range(self):
        voice = Voice.from_bytes(bytes([0x7F] * 155))
        for number in range(1, 7):
            for name, _offset, top in OP:
                self.assertEqual(voice.op(number).get(name), top)
        for name, _offset, top in VOICE:
            self.assertEqual(voice.get(name), top)
        with self.assertRaises(ValueError):
            Voice.from_bytes(bytes(154))

    def test_single_voice_message(self):
        voice = busy_voice(5)
        message = voice.to_sysex()
        self.assertEqual(len(message), 163)
        self.assertEqual(message[:6], bytes([0xF0, 0x43, 0x00, 0x00, 0x01, 0x1B]))
        self.assertEqual(message[-1], 0xF7)
        self.assertEqual((sum(message[6:-2]) + message[-2]) & 0x7F, 0)
        self.assertEqual(Voice.from_sysex(message), voice)
        bad = bytearray(message)
        bad[20] ^= 1
        with self.assertRaises(ValueError):
            Voice.from_sysex(bytes(bad))

    def test_packed_voice(self):
        for seed in range(1, 40):
            voice = busy_voice(seed)
            packed = voice.pack()
            self.assertEqual(len(packed), 128)
            self.assertTrue(all(b < 0x80 for b in packed))
            self.assertEqual(Voice.unpack(packed), voice)

    def test_bank_message(self):
        bank = Bank([busy_voice(seed) for seed in range(32)])
        message = bank.to_sysex()
        self.assertEqual(len(message), 4104)
        self.assertEqual(message[:6], bytes([0xF0, 0x43, 0x00, 0x09, 0x20, 0x00]))
        self.assertEqual(message[-1], 0xF7)
        self.assertEqual((sum(message[6:-2]) + message[-2]) & 0x7F, 0)
        self.assertEqual(checksum(message[6:-2]), message[-2])
        again = Bank.from_sysex(message)
        for i in range(32):
            self.assertEqual(again[i], bank[i], i)
        self.assertEqual(again.to_sysex(), message)

    def test_bank_refuses_a_bad_message(self):
        message = bytearray(Bank().to_sysex())
        with self.assertRaises(ValueError):
            Bank.from_sysex(bytes(message[:-1]))
        flipped = bytearray(message)
        flipped[100] ^= 1
        with self.assertRaises(ValueError):
            Bank.from_sysex(bytes(flipped))
        wrong = bytearray(message)
        wrong[3] = 0x00
        with self.assertRaises(ValueError):
            Bank.from_sysex(bytes(wrong))

    def test_bank_file(self):
        bank = Bank([busy_voice(seed) for seed in range(32)])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bank.syx")
            bank.save(path)
            self.assertEqual(os.path.getsize(path), 4104)
            again = Bank.load(path)
        self.assertEqual(again.to_sysex(), bank.to_sysex())

    def test_a_bank_keeps_its_own_copies(self):
        voice = busy_voice(3)
        bank = Bank()
        bank[4] = voice
        voice.set("algorithm", 0)
        voice.set("feedback", 0)
        self.assertNotEqual(bank[4], voice)

    @unittest.skipUnless(os.path.exists(BANK_FILE), "fmsynth/patches/fmsynth-01.syx isn't built yet")
    def test_the_folder_bank_loads_and_saves_byte_for_byte(self):
        with open(BANK_FILE, "rb") as f:
            raw = f.read()
        bank = Bank.from_sysex(raw)
        self.assertEqual(bank.to_sysex(), raw)
        names = bank.names()
        self.assertEqual(len(set(names)), 32)
        for voice in bank.voices:
            self.assertEqual(Voice.from_sysex(voice.to_sysex()), voice)


if __name__ == "__main__":
    unittest.main()
