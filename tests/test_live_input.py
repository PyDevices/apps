# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Stompbox's and MultiFX's live input on a desktop Python with no `_audioif`.

    python -m unittest tests.test_live_input

A fake capture device stands in for the host's, so nothing here opens audio.
"""

import sys
import threading
import time
import unittest
from importlib import import_module

MODULES = ("apps.stompbox.inputs", "apps.multifx.inputs")
FRAME = 4  # 16-bit stereo


class FakeMic:
    """A capture device. `queued` is what it holds; `block` is how long a read
    waits when it holds nothing, unless it was opened with timeout_ms=0."""

    def __init__(self, fmt, queued=0, block=0.0, **options):
        self.format = fmt
        self.options = options
        self.queued = queued
        self.block = block
        self.reads = 0
        self.opened = False

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    def queued_size(self):
        return self.queued

    def readinto(self, buf):
        self.reads += 1
        n = min(len(buf), self.queued)
        if n == 0:
            # A backend that was told not to wait (timeout_ms=0) says so at once.
            if self.options.get("timeout_ms") != 0:
                time.sleep(self.block)
            return 0
        self.queued -= n
        buf[:n] = bytes(n)
        return n


class FakeBoarddev:
    def __init__(self, **mic):
        self.mic = mic
        self.made = []

    def pcm_in(self, fmt, **options):
        mic = FakeMic(fmt, **self.mic, **options)
        self.made.append(mic)
        return mic


def seconds(fn):
    """How long fn took, run on a thread so a hang fails instead of stalling."""
    box = []

    def run():
        start = time.monotonic()
        fn()
        box.append(time.monotonic() - start)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(3)
    return box[0] if box else None


class LiveInputTest(unittest.TestCase):
    def setUp(self):
        self.saved_audioif = sys.modules.get("_audioif")
        sys.modules["_audioif"] = None  # import raises ImportError
        self.saved_boarddev = sys.modules.get("boarddev")

    def tearDown(self):
        for name, saved in (("_audioif", self.saved_audioif), ("boarddev", self.saved_boarddev)):
            if saved is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved

    def each(self):
        mods = []
        for name in MODULES:
            mod = import_module(name)
            saved = mod._host_backend
            self.addCleanup(setattr, mod, "_host_backend", saved)
            mods.append(mod)
        return mods

    def host(self, mod, backend="sdl2_audio", **mic):
        mod._host_backend = lambda: backend
        fake = FakeBoarddev(**mic)
        sys.modules["boarddev"] = fake
        return fake

    def test_available_with_a_host_backend(self):
        for mod in self.each():
            self.host(mod)
            self.assertTrue(mod.live_available())

    def test_unavailable_without_one(self):
        for mod in self.each():
            mod._host_backend = lambda: None
            self.assertFalse(mod.live_available())

    def test_backend_selection(self):
        from audiodev import auto

        self.addCleanup(setattr, auto, "select_backend", auto.select_backend)
        for mod in self.each():
            for name, want in (("sdl2_audio", "sdl2_audio"), ("alsa_audio", "alsa_audio"),
                               ("win_audio", "win_audio"), ("pygame_audio", None)):
                auto.select_backend = lambda n=name: n
                self.assertEqual(mod._host_backend(), want, name)

    def test_open_live_is_a_host_input_on_the_chosen_device(self):
        for mod in self.each():
            fake = self.host(mod)
            inp = mod.open_live("USB Mic")
            self.assertIsInstance(inp, mod.HostInput)
            mic = fake.made[0]
            self.assertTrue(mic.opened)
            self.assertEqual(mic.options["device"], "USB Mic")
            self.assertEqual(mic.options["timeout_ms"], 0)
            self.assertEqual(inp.clocks, 2)
            self.assertEqual(inp.target, mod.HostInput.TARGET)
            inp.close()

    def test_default_device_is_not_passed(self):
        for mod in self.each():
            fake = self.host(mod, backend="alsa_audio")
            mod.open_live()
            self.assertNotIn("device", fake.made[0].options)
            self.assertNotIn("timeout_ms", fake.made[0].options)

    def test_service_returns_at_once_with_no_data(self):
        for mod in self.each():
            self.host(mod, block=0.1)
            inp = mod.open_live()
            took = seconds(inp.service)
            self.assertIsNotNone(took, "service did not return")
            self.assertLess(took, 0.05)
            self.assertEqual(inp.received, 0)
            self.assertFalse(inp.listening)

    def test_service_returns_with_a_reader_that_always_has_data(self):
        for mod in self.each():
            fake = self.host(mod, queued=1 << 40)
            inp = mod.open_live()
            # Never drained: the ring fills, then the input drops.
            for _ in range(5):
                took = seconds(inp.service)
                self.assertIsNotNone(took, "service did not return")
                self.assertLess(took, 0.2)
            self.assertTrue(inp.listening)
            self.assertGreater(inp.dropped, 0)
            self.assertLessEqual(fake.made[0].reads, 5 * (mod.HostInput.MAX_MOVE // 4096 + 1))

    def test_alsa_style_read_asks_what_is_queued(self):
        for mod in self.each():
            self.host(mod, backend="alsa_audio", queued=4 * FRAME)
            inp = mod.open_live()
            self.assertEqual(inp.service(), 4 * FRAME)
            self.assertEqual(inp.received, 4 * FRAME)

    def test_win_audio_is_available_and_gated_by_queued_size(self):
        for mod in self.each():
            fake = self.host(mod, backend="win_audio", queued=3 * FRAME + 1, block=0.5)
            self.assertTrue(mod.live_available())
            inp = mod.open_live()
            self.assertNotIn("timeout_ms", fake.made[0].options)
            self.assertEqual(inp.service(), 3 * FRAME)
            self.assertEqual(fake.made[0].reads, 1)
            # Nothing queued: no read at all, so a read that waits never runs.
            self.assertEqual(inp.service(), 0)
            self.assertEqual(fake.made[0].reads, 1)

    def test_win_audio_service_returns_with_no_data(self):
        for mod in self.each():
            self.host(mod, backend="win_audio", block=0.5)
            inp = mod.open_live()
            took = seconds(inp.service)
            self.assertIsNotNone(took, "service did not return")
            self.assertLess(took, 0.05)
            self.assertFalse(inp.listening)

    def test_win_audio_service_returns_with_endless_data(self):
        for mod in self.each():
            fake = self.host(mod, backend="win_audio", queued=1 << 40, block=0.5)
            inp = mod.open_live()
            for _ in range(5):
                took = seconds(inp.service)
                self.assertIsNotNone(took, "service did not return")
                self.assertLess(took, 0.2)
            self.assertTrue(inp.listening)
            self.assertLessEqual(fake.made[0].reads, 5 * (mod.HostInput.MAX_MOVE // 4096 + 1))
