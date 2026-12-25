# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.program's `Press` on CPython, whose ``time`` has no ticks: a board with a
touch screen hears a press and times it.

The ticks come from multimer: installed, or in ``lib/`` of an omnipython
checkout named by ``OMNIPYTHON_LIB`` or ``HMILINK_PATH``, or beside this one.
"""

import os
import sys
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))


def _find_multimer():
    """Put multimer on the path; True when it imports."""
    for lib in (
        os.environ.get("OMNIPYTHON_LIB"),
        os.environ.get("HMILINK_PATH"),
        os.path.join(os.path.dirname(ROOT), "omnipython", "lib"),
    ):
        if lib and os.path.isdir(os.path.join(lib, "multimer")) and lib not in sys.path:
            sys.path.append(lib)
    try:
        import multimer  # noqa: F401
    except ImportError:
        return False
    return True


HAVE_MULTIMER = _find_multimer()


def _board_with_touch(touched):
    """A `applibs.program.Board` whose ``board_config`` has only a touch screen."""
    config = types.ModuleType("board_config")
    config.touch_read = lambda: (10, 20) if touched[0] else None
    with mock.patch.dict(sys.modules, {"board_config": config, "board_peripherals": None}):
        from applibs.program import Board

        return Board()


@unittest.skipUnless(HAVE_MULTIMER, "multimer isn't installed and no omnipython checkout was found")
class PressOnCPython(unittest.TestCase):
    def setUp(self):
        self.assertFalse(hasattr(time, "ticks_ms"), "this test is for an interpreter without time.ticks_ms")
        for name in ("applibs.program", "applibs.program.board", "applibs.program.press", "applibs.program.rows"):
            sys.modules.pop(name, None)

    def test_a_touch_is_one_press_and_its_length_is_timed(self):
        from applibs.program import Press

        touched = [False]
        press = Press(_board_with_touch(touched))
        self.assertEqual(press.sources, ["touch"])
        self.assertFalse(press())
        self.assertIsNone(press.held_ms())

        touched[0] = True
        self.assertTrue(press())
        self.assertFalse(press(), "a press held down counts once")
        time.sleep(0.05)
        held = press.held_ms()
        self.assertGreaterEqual(held, 40)
        self.assertLess(held, 5000)

        touched[0] = False
        self.assertFalse(press())
        self.assertIsNone(press.held_ms())
        touched[0] = True
        self.assertTrue(press(), "a second touch is a new press")

    def test_a_source_down_on_the_first_read_is_not_a_press(self):
        from applibs.program import Press

        touched = [True]
        press = Press(_board_with_touch(touched))
        self.assertFalse(press(), "a touch already down when the program starts isn't new")
        self.assertFalse(press())
        self.assertIsNone(press.held_ms())

        touched[0] = False
        self.assertFalse(press())
        touched[0] = True
        self.assertTrue(press(), "once it has been up, the next touch is a press")

    def test_a_boot_button_that_never_reads_up_is_never_a_press(self):
        from applibs.program import Press

        class Stuck:
            def value(self):
                return 0

        board = types.SimpleNamespace(eager=lambda name: None, get=lambda role: Stuck(), has=lambda role: True)
        press = Press(board)
        self.assertEqual(press.sources, ["Boot button"])
        self.assertEqual([press() for _ in range(5)], [False] * 5)

    def test_a_role_the_board_withdraws_stops_being_a_source(self):
        peripherals = types.ModuleType("board_peripherals")
        peripherals.PERIPHERALS = frozenset({"boot_button"})
        peripherals.boot_button = lambda: object()
        with mock.patch.dict(sys.modules, {"board_config": None, "board_peripherals": peripherals}):
            from applibs.program import Board, Press

            board = Board()
            self.assertTrue(board.has("boot_button"))
            peripherals.PERIPHERALS = frozenset()  # what the dev kit's ethernet() does
            self.assertFalse(board.has("boot_button"))
            self.assertIsNone(board.get("boot_button"))
            self.assertEqual(Press(board).sources, [])

    def test_a_press_made_before_the_role_is_withdrawn_stops_hearing_it(self):
        from applibs.program import Press

        pin = types.SimpleNamespace(value=lambda: 1)
        roles = {"boot_button"}
        board = types.SimpleNamespace(
            eager=lambda name: None, get=lambda role: pin, has=lambda role: role in roles
        )
        press = Press(board)
        self.assertFalse(press())  # up: armed
        pin.value = lambda: 0
        self.assertTrue(press(), "a real press while the role is there")
        pin.value = lambda: 1
        press()
        roles.clear()  # the board's ethernet() withdrew it
        pin.value = lambda: 0
        self.assertFalse(press(), "the pin isn't a button any more")


if __name__ == "__main__":
    unittest.main()
