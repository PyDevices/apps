# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Bluetooth MIDI as one of `midi.Inputs`' inputs, with a stand-in for the
radio: turning it on and off, what it says it's doing, and notes, a bank as
system exclusive and a dropped link read through the same parser as USB.

Run with `python -m unittest tests.test_ble` from the folder root, or on
MicroPython with its `unittest` on the path: `micropython tests/test_ble.py`.
"""

import sys
import unittest

# No os.path, so that this also runs on MicroPython.
HERE = __file__.replace("\\", "/")
# The apps folder, which holds the fmsynth package.
ROOT = HERE.rsplit("/fmsynth/tests/", 1)[0] if "/fmsynth/tests/" in HERE else ".."
sys.path.insert(0, ROOT)
sys.path.insert(0, ROOT + "/fmsynth/tests")

import _fake_ble  # noqa: E402

from fmsynth import midi  # noqa: E402
from fmsynth.voice import Bank  # noqa: E402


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


class BleInput(unittest.TestCase):
    def setUp(self):
        self.fake = _fake_ble.install()
        self.sink = Sink()
        self.parser = midi.Parser(self.sink)
        self.inputs = midi.Inputs()

    def on(self):
        self.inputs.set_ble(True)
        return self.fake.made[-1]

    def test_off_until_turned_on(self):
        self.assertIsNone(self.inputs.ble)
        self.assertIsNone(self.inputs.ble_text())
        self.assertEqual(self.fake.made, [])
        self.inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [])

    def test_advertises_under_the_apps_name(self):
        port = self.on()
        self.assertEqual(port.name, "fmsynth")
        self.assertEqual(self.inputs.ble_text(), "BT?")
        self.assertEqual(self.inputs.names(), [])
        port.connect()
        self.assertEqual(self.inputs.ble_text(), "BT")
        self.assertEqual(self.inputs.names(), ["Bluetooth"])
        self.inputs.set_ble(True)  # already on: the same link
        self.assertEqual(len(self.fake.made), 1)

    def test_messages_reach_the_parser_with_their_channel(self):
        port = self.on()
        port.connect()
        port.send((0x94, 60, 100))
        port.send((0xB4, 1, 64))
        port.send((0xE4, 0, 96))
        port.send((0xC4, 7))
        port.send((0x84, 60, 0))
        self.inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 60, 100, 4), ("cc", 1, 64, 4), ("bend", 96 << 7, 4),
                                           ("program", 7, 4), ("off", 60, 4)])

    def test_a_bank_as_sysex_arrives_whole(self):
        port = self.on()
        port.connect()
        bank = Bank()
        bank[3].name = "OVER BLE"
        dump = bytes(bank.to_sysex())
        port.send((0x90, 60, 100))
        port.send(dump)
        port.send((0x80, 60, 0))
        for _ in range(4):  # 64 reads of 64 bytes a poll: a bank takes two
            self.inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 60, 100, 0), ("sysex", dump), ("off", 60, 0)])

    def test_turning_it_off_lets_go_of_what_sounds(self):
        port = self.on()
        port.connect()
        port.send((0x92, 64, 90))
        self.inputs.poll(self.parser)
        self.inputs.set_ble(False, self.parser)
        self.assertTrue(port.closed)
        self.assertIsNone(self.inputs.ble)
        self.assertIsNone(self.inputs.ble_text())
        self.assertEqual(self.sink.calls, [("on", 64, 90, 2), ("off", 64, 2)])

    def test_a_dropped_link_lets_go_and_waits_again(self):
        port = self.on()
        port.connect()
        port.send((0x90, 50, 80))
        self.inputs.poll(self.parser)
        port.drop()
        self.inputs.poll(self.parser)
        self.assertEqual(self.sink.calls[-1], ("off", 50, 0))
        self.assertEqual(self.inputs.ble_text(), "BT?")
        self.assertIs(self.inputs.ble, port)

    def test_a_link_that_stops_is_said_and_not_retried(self):
        port = self.on()
        port.connect()
        port.send((0x90, 50, 80))
        port.fail(OSError("radio gone"))
        self.inputs.poll(self.parser)
        self.assertEqual(self.sink.calls, [("on", 50, 80, 0), ("off", 50, 0)])
        self.inputs.poll(self.parser)
        self.assertIsNone(self.inputs.ble)
        self.assertTrue(port.closed)
        self.assertEqual(self.inputs.ble_why, "radio gone")
        self.assertEqual(self.inputs.ble_text(), "BT ERR")
        self.inputs.poll(self.parser)  # nothing more is read or raised
        self.inputs.set_ble(True)
        self.assertEqual(len(self.fake.made), 2)
        self.assertEqual(self.inputs.ble_text(), "BT?")

    def test_failing_to_start_raises_and_is_kept(self):
        self.fake.refuse.append(MemoryError("no room for Bluetooth"))
        with self.assertRaises(MemoryError):
            self.inputs.set_ble(True)
        self.assertIsNone(self.inputs.ble)
        self.assertEqual(self.inputs.ble_why, "no room for Bluetooth")
        self.assertEqual(self.inputs.ble_text(), "BT ERR")

    def test_a_midiports_without_accept_lets_every_device_in(self):
        self.fake.takes_accept[0] = False
        self.inputs.set_ble(True, accept=lambda address: False)
        port = self.fake.made[-1]
        self.assertTrue(port.connect("aa:bb:cc:00:00:02"))
        self.assertEqual(self.inputs.ble_text(), "BT")
        self.assertEqual(self.inputs.ble_refused(), 0)

    def test_close_turns_it_off(self):
        port = self.on()
        self.inputs.close()
        self.assertTrue(port.closed)
        self.assertIsNone(self.inputs.ble)

    def test_a_computer_has_no_bluetooth_input_of_its_own(self):
        if sys.implementation.name == "cpython":
            self.assertFalse(midi.ble_available())


if __name__ == "__main__":
    unittest.main()
