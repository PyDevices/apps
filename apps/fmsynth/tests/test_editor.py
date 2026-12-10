# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The editor, the engine's silent stand-in and the MIDI parser, with no display.

Run with `python -m unittest tests.test_editor` from the folder root.
"""

import os
import sys
import tempfile
import unittest

# The apps folder, which holds the fmsynth package.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
# applibs.app, from the repository's lib/.
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "lib"))

from applibs.app import assets  # noqa: E402
from fmsynth.editor import DEFAULT_BANK, Editor  # noqa: E402
from fmsynth.engine import Silent  # noqa: E402
from fmsynth.midi import Parser  # noqa: E402
from fmsynth.voice import Bank, Voice  # noqa: E402


class FakeEngine:
    """Keeps the last voice it was handed."""

    def __init__(self):
        self.patches = []

    def patch(self, data):
        self.patches.append(bytes(data))


def named_bank():
    bank = Bank()
    for i, voice in enumerate(bank.voices):
        voice.name = "VOICE %02d" % (i + 1)
        voice.set("algorithm", i)
    return bank


class EditorTest(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.editor = Editor(self.engine)
        self.editor.use_bank(named_bank())

    def test_an_edit_reaches_the_engine_and_not_the_bank(self):
        editor = self.editor
        editor.select(3)
        self.assertFalse(editor.edited)
        editor.set_op(2, "level", 77)
        editor.set_voice("feedback", 5)
        sent = self.engine.patches[-1]
        self.assertEqual(len(sent), 155)
        self.assertEqual(sent[84 + 16], 77)
        self.assertEqual(sent[135], 5)
        self.assertTrue(editor.edited)
        self.assertEqual(editor.bank[3].op(2).get("level"), 0)

    def test_compare_plays_the_stored_voice_and_blocks_edits(self):
        editor = self.editor
        editor.set_voice("feedback", 7)
        editor.compare(True)
        self.assertEqual(self.engine.patches[-1][135], 0)
        self.assertFalse(editor.set_voice("feedback", 3))
        editor.compare(False)
        self.assertEqual(self.engine.patches[-1][135], 7)

    def test_store_then_select_keeps_the_edit(self):
        editor = self.editor
        editor.select(5)
        editor.set_op(6, "coarse", 9)
        editor.store()
        self.assertFalse(editor.edited)
        editor.select(0)
        editor.select(5)
        self.assertEqual(editor.voice.op(6).get("coarse"), 9)

    def test_select_drops_an_edit_that_was_not_stored(self):
        editor = self.editor
        editor.set_voice("transpose", 36)
        editor.select(1)
        editor.select(0)
        self.assertEqual(editor.voice.get("transpose"), 24)

    def test_init_voice(self):
        self.editor.init_voice()
        self.assertEqual(self.editor.voice, Voice())
        self.assertTrue(self.editor.edited)

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as folder:
            editor = Editor(FakeEngine(), save_folder=folder)
            editor.use_bank(named_bank())
            editor.select(2)
            editor.set_op(1, "detune", 12)
            editor.store()
            path = editor.save()
            self.assertEqual(os.path.basename(path), "user-01.syx")
            self.assertEqual(editor.files(), [("user-01.syx", path)])
            other = Editor(FakeEngine(), save_folder=folder)
            self.assertEqual(other.open_default(), "user-01.syx")
            self.assertEqual(other.bank[2].op(1).get("detune"), 12)
            self.assertEqual(other.file, "user-01.syx")
            # A file that is not a bank is not offered.
            with open(os.path.join(folder, "notes.syx"), "wb") as f:
                f.write(b"\xf0\x7e\xf7")
            self.assertEqual(len(other.files()), 1)

    def test_a_frozen_app_opens_its_own_bank(self):
        # Frozen into a firmware, the app's patches folder is no folder:
        # applibs.app.index carried the bank in _appkit_files.
        bank = named_bank()
        bank[0].name = "FROZEN"
        here = "frozen_apps/fmsynth"
        saved = assets._files
        assets._files = {here + "/patches/" + DEFAULT_BANK: bank.to_sysex()}
        try:
            editor = Editor(FakeEngine(), [here + "/patches"])
            self.assertEqual(editor.open_default(), DEFAULT_BANK)
        finally:
            assets._files = saved
        self.assertEqual(editor.bank[0].name, "FROZEN")
        self.assertEqual(editor.file, DEFAULT_BANK)

    def test_sysex_bank_and_voice(self):
        editor = self.editor
        heard = []
        editor.on_change = heard.append
        bank = named_bank()
        bank[0].name = "FROM MIDI"
        editor.file = "opened.syx"
        self.assertEqual(editor.load_sysex(bank.to_sysex()), "bank")
        self.assertEqual(editor.voice.name, "FROM MIDI")
        # A bank from MIDI isn't the file that was open.
        self.assertIsNone(editor.file)
        single = Voice()
        single.name = "ONE VOICE"
        self.assertEqual(editor.load_sysex(single.to_sysex()), "voice")
        self.assertEqual(editor.voice.name, "ONE VOICE")
        self.assertTrue(editor.edited)
        self.assertEqual(heard, ["bank", "voice"])
        self.assertIsNone(editor.load_sysex(b"\xf0\x7e\x00\x06\x01\xf7"))
        bad = bytearray(bank.to_sysex())
        bad[50] ^= 1
        with self.assertRaises(ValueError):
            editor.load_sysex(bytes(bad))


class Sink:
    def __init__(self):
        self.calls = []

    def note_on(self, note, velocity, channel):
        self.calls.append(("on", note, velocity, channel))

    def note_off(self, note, channel):
        self.calls.append(("off", note, channel))

    def control(self, controller, value, channel):
        self.calls.append(("cc", controller, value, channel))

    def bend(self, value, channel):
        self.calls.append(("bend", value, channel))

    def program(self, number, channel):
        self.calls.append(("program", number, channel))

    def sysex(self, message):
        self.calls.append(("sysex", bytes(message)))


def feed(parser, data, chunk=64):
    data = bytes(data)
    for i in range(0, len(data), chunk):
        part = data[i:i + chunk]
        parser.feed(part, len(part))


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.sink = Sink()
        self.parser = Parser(self.sink)

    def test_channel_messages(self):
        feed(self.parser, [0x90, 60, 100, 62, 0, 0x81, 60, 0, 0xB0, 1, 127, 64, 127, 0xE0, 0, 64, 0xC3, 7])
        self.assertEqual(self.sink.calls, [
            ("on", 60, 100, 0), ("off", 62, 0), ("off", 60, 1), ("cc", 1, 127, 0), ("cc", 64, 127, 0),
            ("bend", 8192, 0), ("program", 7, 3),
        ])

    def test_a_bank_arrives_whole_across_reads(self):
        message = named_bank().to_sysex()
        feed(self.parser, bytes([0x90, 60, 100]) + message + bytes([0x80, 60, 0]), chunk=61)
        self.assertEqual(self.sink.calls[0], ("on", 60, 100, 0))
        self.assertEqual(self.sink.calls[1], ("sysex", message))
        self.assertEqual(self.sink.calls[2], ("off", 60, 0))

    def test_real_time_inside_a_message_is_dropped(self):
        message = Voice().to_sysex()
        mixed = message[:40] + b"\xf8\xfe" + message[40:]
        feed(self.parser, mixed)
        self.assertEqual(self.sink.calls, [("sysex", message)])

    def test_a_message_too_long_is_dropped(self):
        feed(self.parser, b"\xf0" + bytes(5000) + b"\xf7" + bytes([0x90, 60, 1]))
        self.assertEqual(self.sink.calls, [("on", 60, 1, 0)])


class SilentTest(unittest.TestCase):
    def test_the_stand_in_logs_what_it_is_asked(self):
        silent = Silent()
        silent.press(60, 90)
        silent.release(60)
        silent.release_all()
        self.assertEqual(silent.log, [("press", 60, 90), ("release", 60), ("release_all",)])


if __name__ == "__main__":
    unittest.main()
