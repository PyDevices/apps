# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The bank packs to the classic formats and unpacks to what went in.

Run with `python -m unittest tests.test_make_bank` from the folder root, or
with pytest.
"""

import os
import sys
import unittest

# The apps folder, which holds the fmsynth package.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "fmsynth", "tools"))

import make_bank  # noqa: E402


class BankTest(unittest.TestCase):
    def setUp(self):
        self.voices = make_bank.bank()
        self.msg = make_bank.pack_bank(self.voices)

    def test_bank_shape(self):
        self.assertEqual(len(self.voices), 32)
        self.assertEqual(len(self.msg), 4104)
        self.assertEqual(self.msg[:6], bytes([0xF0, 0x43, 0x00, 0x09, 0x20, 0x00]))
        self.assertEqual(self.msg[-1], 0xF7)
        self.assertTrue(all(b < 0x80 for b in self.msg[1:-1]))

    def test_checksum(self):
        data = self.msg[6:-2]
        self.assertEqual(len(data), 4096)
        self.assertEqual((sum(data) + self.msg[-2]) & 0x7F, 0)

    def test_bad_checksum_is_refused(self):
        bad = bytearray(self.msg)
        bad[100] ^= 1
        with self.assertRaises(ValueError):
            make_bank.unpack_bank(bytes(bad))

    def test_bank_round_trip(self):
        self.assertEqual(make_bank.unpack_bank(self.msg), self.voices)

    def test_names(self):
        names = [vc["name"] for vc in self.voices]
        self.assertEqual(len(set(names)), 32)
        for i, name in enumerate(names):
            self.assertTrue(1 <= len(name) <= 10, name)
            self.assertEqual(name, name.strip())
            self.assertTrue(all(32 <= ord(c) < 127 for c in name), name)
            stored = self.msg[6 + i * 128 + 118:6 + i * 128 + 128]
            self.assertEqual(stored, name.ljust(10).encode("ascii"))

    def test_single_round_trip(self):
        for vc in self.voices:
            msg = make_bank.pack_single(vc)
            self.assertEqual(len(msg), 163)
            self.assertEqual(len(msg[6:-2]), 155)
            self.assertEqual((sum(msg[6:-2]) + msg[-2]) & 0x7F, 0)
            self.assertEqual(make_bank.unpack_single(msg), vc)

    def test_parameters_in_range(self):
        for vc in self.voices:
            self.assertIn(vc["algorithm"], range(1, 33))
            self.assertIn(vc["feedback"], range(8))
            self.assertIn(vc["transpose"], range(49))
            self.assertIn(vc["lfo"]["wave"], range(6))
            self.assertIn(vc["lfo"]["pitch_sens"], range(8))
            for key in ("speed", "delay", "pitch_depth", "amp_depth"):
                self.assertIn(vc["lfo"][key], range(100))
            for x in vc["pitch_eg"]["rates"] + vc["pitch_eg"]["levels"]:
                self.assertIn(x, range(100))
            self.assertEqual(len(vc["ops"]), 6)
            for o in vc["ops"]:
                for x in o["rates"] + o["levels"]:
                    self.assertIn(x, range(100))
                for key in ("break_point", "left_depth", "right_depth", "level", "fine"):
                    self.assertIn(o[key], range(100))
                self.assertIn(o["detune"], range(15))
                self.assertIn(o["coarse"], range(32))
                self.assertIn(o["vel"], range(8))
                self.assertIn(o["rate_scale"], range(8))
                self.assertIn(o["ams"], range(4))

    def test_every_voice_has_a_loud_carrier(self):
        for vc in self.voices:
            carriers = make_bank.CARRIERS[vc["algorithm"]]
            loudest = max(vc["ops"][n - 1]["level"] for n in carriers)
            self.assertGreaterEqual(loudest, 90, vc["name"])

    def test_ratio_and_fixed_lookup(self):
        self.assertEqual(make_bank._nearest_ratio(1.0), (1, 0))
        self.assertEqual(make_bank._nearest_ratio(0.5), (0, 0))
        self.assertEqual(make_bank._nearest_ratio(3.5), (2, 75))
        self.assertEqual(make_bank._nearest_ratio(14), (14, 0))
        self.assertEqual(make_bank._nearest_fixed(100), (2, 0))
        self.assertEqual(make_bank._nearest_fixed(1000), (3, 0))

    def test_file_on_disk_matches(self):
        path = os.path.join(ROOT, "fmsynth", "patches", "fmsynth-01.syx")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.msg)


if __name__ == "__main__":
    unittest.main()
