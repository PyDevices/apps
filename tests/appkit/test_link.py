# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run the Link screen, lifetime and UDP contracts."""

import sys
import tempfile

from _harness import ContractCase, TESTS, need_micropython, run

CONTRACT = TESTS / "link_contract.py"
SIZES = ("240x240", "240x320", "170x320", "320x240", "480x320", "800x480", "1024x600")


class LinkContract(ContractCase):
    def screens(self, interpreter):
        for size in SIZES:
            with self.subTest(size=size):
                result = run([*interpreter, CONTRACT], extra_env={"LINK_SIZE": size})
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.count("resources released"), 14, result.stdout)

    def test_cpython_screens(self):
        self.screens([sys.executable])

    def test_micropython_screens(self):
        self.screens([need_micropython(self), "-X", "heapsize=64M"])

    def test_restart_remembers_the_mode(self):
        with tempfile.TemporaryDirectory() as kept:
            first = run([sys.executable, CONTRACT], state_dir=kept)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            second = run([sys.executable, CONTRACT], state_dir=kept, extra_env={"LINK_RESUME": "1"})
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)

    def test_udp(self):
        result = run([sys.executable, CONTRACT], extra_env={"LINK_WIRE": "1"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("audio frames"), 7, result.stdout)

    def test_removing_ring_fails(self):
        result = run([sys.executable, CONTRACT], extra_env={"LINK_WIRE": "1", "LINK_PLANT": "no-ring"})
        self.assertFailsWith(result, "the door's ring didn't play the house chime")

    def test_leaving_finder_open_fails(self):
        result = run([sys.executable, CONTRACT], extra_env={"LINK_PLANT": "keep-finder"})
        self.assertFailsWith(result, "a transport, finder, camera or GPIO stayed open")
