# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A board's links chosen for MIDI in in Connections as one of `midi.Inputs`'
inputs, with stand-ins for the links: notes, a bank as system exclusive, a
new choice and a link that stops, read through the same parser as USB; and
no Bluetooth MIDI of FM Synth's own beside them.

Run with `python -m unittest tests.test_links` from the folder root, or on
MicroPython with its `unittest` on the path: `micropython tests/test_links.py`.
"""

import sys
import unittest

# No os.path, so that this also runs on MicroPython.
HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)
sys.path.insert(0, ROOT + "/fmsynth/tests")

import _fake_links  # noqa: E402

from fmsynth import midi  # noqa: E402
from fmsynth.voice import Bank  # noqa: E402


class Board:
    """``sys`` on a board with no USB host to hear."""

    platform = "esp32"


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


class ChosenLinks(unittest.TestCase):
    def setUp(self):
        self.fake = _fake_links.install()
        self.sink = Sink()
        self.parser = midi.Parser(self.sink)
        self.real_sys = midi.sys
        midi.sys = Board

    def tearDown(self):
        midi.sys = self.real_sys

    def test_nothing_chosen_says_where_to_choose(self):
        inputs = midi.Inputs().open()
        self.assertEqual(inputs.kind, "board")
        self.assertEqual(inputs.why, midi.NO_LINK)
        self.assertEqual(inputs.names(), [])
        inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [])

    def test_the_link_chosen_is_read(self):
        port, = self.fake.choose("Paired device over Bluetooth")
        inputs = midi.Inputs().open()
        self.assertIsNone(inputs.why)
        self.assertEqual(inputs.names(), ["Paired device over Bluetooth"])
        port.send((0x94, 60, 100))
        port.send((0xB4, 1, 64))
        port.send((0xE4, 0, 96))
        port.send((0xC4, 7))
        port.send((0x84, 60, 0))
        inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 60, 100, 4), ("cc", 1, 64, 4), ("bend", 96 << 7, 4),
                                           ("program", 7, 4), ("off", 60, 4)])

    def test_a_bank_as_sysex_arrives_whole(self):
        port, = self.fake.choose("Connected USB host")
        inputs = midi.Inputs().open()
        bank = Bank()
        bank[3].name = "OVER LINK"
        dump = bytes(bank.to_sysex())
        port.send((0x90, 60, 100))
        port.send(dump)
        port.send((0x80, 60, 0))
        inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 60, 100, 0), ("sysex", dump), ("off", 60, 0)])

    def test_a_new_choice_moves_it(self):
        self.fake.choose("Paired device over Bluetooth")
        inputs = midi.Inputs().open()
        first = self.fake.merged[-1]
        socket, = self.fake.choose("MIDI socket")
        inputs.open_chosen()
        self.assertTrue(first.closed, "the port read before is let go")
        self.assertEqual(inputs.names(), ["MIDI socket"])
        socket.send((0x90, 61, 70))
        inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 61, 70, 0)])
        self.fake.choose()
        inputs.open_chosen()
        self.assertEqual(inputs.names(), [])
        self.assertEqual(inputs.why, midi.NO_LINK)

    def test_a_link_that_stops_is_said(self):
        port, = self.fake.choose("Paired device over Bluetooth")
        inputs = midi.Inputs().open()
        port.fail(OSError("radio gone"))
        inputs.poll(self.parser)
        self.assertIsNone(inputs.chosen)
        self.assertEqual(inputs.why, "MIDI: radio gone")
        inputs.poll(self.parser)  # nothing more is read or raised

    def test_close_lets_go_of_the_port_not_the_links(self):
        port, = self.fake.choose("Paired device over Bluetooth")
        inputs = midi.Inputs().open()
        inputs.close()
        self.assertTrue(self.fake.merged[-1].closed)
        self.assertFalse(port.closed, "the board's link stays open for the next program")

    def test_no_bluetooth_of_its_own(self):
        # The board's Bluetooth MIDI is the link chosen in Connections: a
        # second one opened here would fight it for the radio.
        self.assertFalse(hasattr(midi.Inputs, "set_ble"))
        inputs = midi.Inputs().open()
        inputs.close()
        self.assertEqual(self.fake.made, [])


if __name__ == "__main__":
    unittest.main()
