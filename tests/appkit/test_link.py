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

    def check(self, name, **env):
        result = run([sys.executable, CONTRACT], timeout=15, extra_env={"LINK_CHECK": name, **env})
        self.assertPasses(result, "PASS ")

    def test_finder_handoff(self):
        self.check("finder_handoff")

    def test_listener_handoff_without_search(self):
        for mode in ("baby_monitor", "doorbell"):
            with self.subTest(mode=mode):
                self.check("listener_handoff", LINK_MODE=mode, LINK_SEARCH="0")

    def test_listener_handoff_during_search(self):
        for mode in ("baby_monitor", "doorbell"):
            with self.subTest(mode=mode):
                self.check("listener_handoff", LINK_MODE=mode, LINK_SEARCH="1")

    def test_listener_handoff_to_different_mode(self):
        for mode, discovery, searching in (
            ("doorbell", "network", "0"),
            ("baby_monitor", "network", "0"),
            ("baby_monitor", "network", "1"),
            ("baby_monitor", "hotspot", "1"),
        ):
            with self.subTest(mode=mode, discovery=discovery, searching=searching):
                self.check("listener_handoff", LINK_MODE=mode, LINK_OTHER=discovery,
                           LINK_LISTENER_SEARCH=searching)

    def test_alert_handoff(self):
        for mode in ("doorbell", "baby_monitor", "walkie_talkie", "hands_free",
                     "video_doorbell", "videophone", "surveillance_camera"):
            with self.subTest(mode=mode):
                self.check("alert_handoff", LINK_MODE=mode)

    def test_keyboard_order(self):
        self.check("keyboard_order")

    def test_doorbell_release(self):
        for mode, side in (("doorbell", "house"), ("video_doorbell", "inside"), ("video_doorbell", "door"),
                           ("videophone", "")):
            with self.subTest(mode=mode, side=side):
                self.check("doorbell_release", LINK_MODE=mode, LINK_SIDE=side)

    def test_video_answer(self):
        self.check("video_answer", LINK_SIZE="1280x720")

    def test_mode_glyphs(self):
        self.check("mode_glyphs")

    def test_picker_layout(self):
        for size in SIZES + ("320x170", "320x480", "480x480"):
            with self.subTest(size=size):
                self.check("picker_layout", LINK_SIZE=size)

    def test_video_notice(self):
        for size in ("240x240", "240x320", "320x240", "320x480"):
            with self.subTest(size=size):
                self.check("visible_notice", LINK_SIZE=size)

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
