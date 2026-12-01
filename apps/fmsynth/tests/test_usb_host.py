# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A board's USB host as one of `midi.Inputs`' inputs: taken as it runs, so
FM Synth opened from a launcher that started the host hears the keyboard
already plugged in and leaves the host running when it closes.

Run with `python -m unittest tests.test_usb_host` from the folder root.
"""

import sys
import types
import unittest
from unittest import mock

# No os.path, as in the other tests here.
HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)

from fmsynth import midi  # noqa: E402
from fmsynth.midi import Inputs  # noqa: E402


class HostTests(unittest.TestCase):
    """A board's USB host is taken as it runs: an app opened from a launcher
    that started it hears what's plugged in and leaves the host running when
    it closes. Only a host the app started itself is stopped."""

    def _open(self, running):
        calls = []
        core = types.ModuleType("usb.core")
        core.running = lambda: running
        core.start = lambda *a, **k: calls.append(("start", a, k))
        core.stop = lambda: calls.append(("stop",))
        usb = types.ModuleType("usb")
        usb.__path__ = []
        usb.core = core
        port = types.SimpleNamespace(devices=[], close=lambda: None)
        out = types.SimpleNamespace(close=lambda: None)
        usb_host = types.ModuleType("midiports.usb_host")
        usb_host.all_ports = lambda: calls.append(("all_ports",)) or (port, out)
        ports = types.ModuleType("midiports")
        ports.__path__ = []
        ports.usb_host = usb_host
        modules = {"usb": usb, "usb.core": core, "midiports": ports, "midiports.usb_host": usb_host}
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(midi, "sys", types.SimpleNamespace(platform="esp32")):
            inputs = Inputs().open()
            inputs.close()
        return inputs, calls

    def test_a_running_host_is_joined_and_left_running(self):
        inputs, calls = self._open(running=True)
        self.assertEqual(inputs.kind, "usb", inputs.why)
        self.assertEqual(calls, [("all_ports",)], "no start at a speed of its own, and no stop")

    def test_a_host_it_started_is_stopped_on_close(self):
        inputs, calls = self._open(running=False)
        self.assertEqual(inputs.kind, "usb", inputs.why)
        self.assertEqual(calls, [("all_ports",), ("stop",)])


if __name__ == "__main__":
    unittest.main()
