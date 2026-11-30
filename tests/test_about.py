# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""About's facts leave out what a platform can't say, and its credits follow the repository's notices."""

import importlib.util
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


facts = _load("about_facts", "apps/about/facts.py")


class FactsTest(unittest.TestCase):
    def test_a_board_row_with_no_answer_is_not_there(self):
        rows = facts.board_rows({"board": None, "cpu": "ESP32-S3", "mhz": 240}, "kitchen")
        self.assertEqual(rows, [("Name", "kitchen"), ("Chip", "ESP32-S3, 240 MHz")])

    def test_firmware_rows_name_only_what_is_known(self):
        rows = dict(facts.firmware_rows({"python": "MicroPython 1.30.0", "built": None}))
        self.assertEqual(rows["Python"], "MicroPython 1.30.0")
        self.assertNotIn("Built", rows)

    def test_no_address_means_no_address_row(self):
        self.assertNotIn("Address", dict(facts.network_rows(None)))
        self.assertEqual(dict(facts.network_rows("192.168.1.5"))["Address"], "192.168.1.5")

    def test_sizes(self):
        self.assertEqual(facts.size(512 * 1024), "512 KB")
        self.assertEqual(facts.size(7880000), "7.88 MB")
        self.assertEqual(facts.size(3000000000), "3.00 GB")

    def test_a_wrapped_paragraph_is_joined_and_a_list_is_not(self):
        self.assertEqual(facts.reflow("one\ntwo\n\nthree"), "one two\n\nthree")
        self.assertEqual(facts.reflow("Fonts\n    KoHo\n    Bold"), "Fonts\n    KoHo\n    Bold")

    def test_the_installed_packages_are_ours(self):
        names = [n for n, _ in facts.packages()]
        self.assertEqual(names, sorted(names, key=str.lower))
        self.assertNotIn("pip", names)

    def test_a_computer_is_not_a_board(self):
        self.assertFalse(facts.on_board())
        self.assertEqual(facts.notices(), [])


class CreditsTest(unittest.TestCase):
    def test_credits_follow_the_notices(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "about_credits.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_apps_notice_reaches_the_credits(self):
        credits = _load("about_credits_data", "apps/about/credits.py")
        text = "\n".join(t for _, t in credits.SECTIONS)
        for name in os.listdir(os.path.join(ROOT, "apps")):
            path = os.path.join(ROOT, "apps", name, "NOTICE")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    self.assertIn(f.read().strip().rsplit("\n\n", 1)[-1], text, name)


if __name__ == "__main__":
    unittest.main()
