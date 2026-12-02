# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""``soundmodule.run``: the headless runner's loop, blocking and awaited, and
the Web MIDI ports it opens in a browser page.

    python -m unittest tests.test_soundmodule_run

Plays a real note through the engine, so it needs audiodsp installed and the
audioinstruments and audioeffects checkouts the engine tests use.
"""

import asyncio
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "lib"))
sys.path.insert(0, str(TESTS))

from test_engine import audio_libs  # noqa: E402

for _lib in audio_libs():
    if _lib not in sys.path:
        sys.path.append(_lib)

from soundmodule import engine, run  # noqa: E402

# Bank 80 is audioinstruments' own, so no SoundFont is needed; poly106 is the
# instrument the engine contract hears too. The note is held, and the run ends
# on --idle.
NOTE = (bytes([0xB0, 0, engine.BANK_INSTRUMENTS]), bytes([0xC0, engine.INSTRUMENTS.index("poly106")]),
        bytes([0x90, 60, 127]))


class Port:
    """A MIDI input that hands over one message per read, then nothing."""

    def __init__(self, messages):
        self.messages = list(messages)

    def readinto(self, buf, nbytes=None):
        if not self.messages:
            return None
        message = self.messages.pop(0)
        buf[: len(message)] = message
        return len(message)

    def close(self):
        pass


class Loops(unittest.TestCase):
    def play(self, awaited):
        try:
            import audioinstruments  # noqa: F401
            module = engine.Module(run.RATE, run.CHANNELS)
        except ImportError as e:
            self.skipTest("no audio libraries: %s" % (e,))
        module.prepare()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "take.wav")
            wav = run.Wav(path)
            args = (module, Port(NOTE), wav, 5, 0.3, None, 0.2)
            if awaited:
                total, _ = asyncio.run(run.serve_async(*args))
            else:
                total, _ = run.serve(*args)
            wav.close()
            with open(path, "rb") as f:
                data = f.read()[44:]
        module.close()
        played = [p.played[k][0] for p in module.parts for k in p.played]
        loudest = max(abs(int.from_bytes(data[i:i + 2], "little", signed=True)) for i in range(0, len(data), 2))
        part = module.parts[0]
        why = "error %r; engine %s; instruments %r; channel 1 bank %r program %r, wanted %r" % (
            module.error, engine.__file__, module.instruments, part.bank_msb, part.program, module.wanted(part))
        return total, played, loudest, why

    def test_blocking_loop_plays_the_note(self):
        total, played, loudest, error = self.play(False)
        self.assertEqual((total, played), (8, [1]), error)
        self.assertGreater(loudest, 300)

    def test_awaited_loop_plays_the_note(self):
        total, played, loudest, error = self.play(True)
        self.assertEqual((total, played), (8, [1]), error)
        self.assertGreater(loudest, 300)


class BrowserPorts(unittest.TestCase):
    def test_a_page_opens_web_midi_on_every_input(self):
        opened = []
        webmidi = types.ModuleType("midiports.webmidi")
        webmidi.page_in = lambda name: opened.append(("in", name)) or "in"
        webmidi.page_out = lambda name: opened.append(("out", name)) or "out"
        package = types.ModuleType("midiports")
        package.webmidi = webmidi
        saved = {k: sys.modules.get(k) for k in ("midiports", "midiports.webmidi")}
        sys.modules.update({"midiports": package, "midiports.webmidi": webmidi})
        browser = run.BROWSER
        run.BROWSER = True
        try:
            port = run._args([])["port"]
            self.assertEqual(run._open_ports(port, None), ("in", "out"))
        finally:
            run.BROWSER = browser
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.assertEqual(opened, [("in", ""), ("out", "")])


if __name__ == "__main__":
    unittest.main()
