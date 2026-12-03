# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""``soundmodule.run``: the headless runner's loop, blocking and awaited, and
the Web MIDI ports it opens in a browser page.

    python -m unittest tests.test_soundmodule_run

Plays a real note through the engine, so it needs audiodsp installed and the
audioinstruments and audioeffects checkouts the engine tests use. The note
plays in a Python of its own, with their ``lib`` folders on its path: in the
suite's process another test may already hold a native module those would
load a second time.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "lib"))
sys.path.insert(0, str(TESTS))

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


def play(awaited):
    """Play NOTE through the runner into a WAV; what came in, what played,
    the loudest sample and why a note didn't play."""
    module = engine.Module(run.RATE, run.CHANNELS)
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
    return {"total": total, "played": played, "loudest": loudest, "error": repr(module.error)}


class Loops(unittest.TestCase):
    def play(self, awaited):
        from test_engine import audio_libs

        libs = audio_libs()
        if len(libs) < 2:
            self.skipTest("no audioinstruments and audioeffects checkouts")
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(libs + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        done = subprocess.run([sys.executable, __file__, "--play", "awaited" if awaited else "blocking"],
                              env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_blocking_loop_plays_the_note(self):
        r = self.play(False)
        self.assertEqual((r["total"], r["played"]), (8, [1]), r["error"])
        self.assertGreater(r["loudest"], 300)

    def test_awaited_loop_plays_the_note(self):
        r = self.play(True)
        self.assertEqual((r["total"], r["played"]), (8, [1]), r["error"])
        self.assertGreater(r["loudest"], 300)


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


class BoardPorts(unittest.TestCase):
    """On a board the computer plays the module over USB MIDI, and the
    sound goes to the board's own audio_out."""

    def test_a_board_opens_its_usb_midi_ports_whatever_the_name(self):
        usb_device = types.ModuleType("midiports.usb_device")
        usb_device.ports = lambda: ("in", "out")
        package = types.ModuleType("midiports")
        package.usb_device = usb_device
        saved = {k: sys.modules.get(k) for k in ("midiports", "midiports.usb_device")}
        sys.modules.update({"midiports": package, "midiports.usb_device": usb_device})
        board = engine.BOARD
        engine.BOARD = True
        try:
            self.assertEqual(run._open_ports(run._args([])["port"], None), ("in", "out"))
        finally:
            engine.BOARD = board
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_playing_needs_no_get_buffer(self):
        # CircuitPython's audiocore on a board has no get_buffer.
        saved = sys.modules.get("audiocore")
        sys.modules["audiocore"] = types.ModuleType("audiocore")
        try:
            server = run._Server(None, None, None, 1, None, None, 0, out=object())
        finally:
            if saved is None:
                sys.modules.pop("audiocore", None)
            else:
                sys.modules["audiocore"] = saved
        self.assertFalse(hasattr(server, "get_buffer"))

    def test_an_out_with_only_deinit_is_released(self):
        # audiobusio.I2SOut, a CircuitPython board's audio_out, has no close.
        released = []
        out = types.SimpleNamespace(deinit=lambda: released.append(True))
        run._stop_sound(None, out)
        self.assertEqual(released, [True])

if __name__ == "__main__":
    if sys.argv[1:2] == ["--play"]:
        print(json.dumps(play(sys.argv[2] == "awaited")))
    else:
        unittest.main()
