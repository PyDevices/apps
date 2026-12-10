# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.backlight: which boards can dim, and the level saved in the data root."""

import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent

# backlight needs only applibs.app.data; the rest of applibs.app wants icons and multimer.
_package = types.ModuleType("applibs.app")
_package.__path__ = [str(ROOT / "lib" / "applibs" / "app")]
with mock.patch.dict(sys.modules, {"applibs.app": _package}):
    for _name in ("applibs.app.data", "applibs.app.backlight"):
        sys.modules.pop(_name, None)
    data = importlib.import_module("applibs.app.data")
    backlight = importlib.import_module("applibs.app.backlight")


class _PWM:
    def __init__(self):
        self.duty = None

    def duty_u16(self, v):
        self.duty = v


class _Pin:
    def __init__(self):
        self.on = None

    def value(self, v):
        self.on = v


class _Driver:
    """A displaydev driver: brightness -1 when it has nothing to set."""

    def __init__(self, brightness=1.0, pin=None, pwm=False):
        self.brightness = brightness
        self._backlight_pin = pin
        self._backlight_is_pwm = pwm


def _board(**kw):
    return type("board_config", (), kw)


class BacklightTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        data.set_root(self._dir.name)
        self.addCleanup(data.set_root, None)
        self.addCleanup(self._dir.cleanup)

    def _with(self, board):
        return mock.patch.dict(sys.modules, {"board_config": board})

    def test_which_boards_can_dim(self):
        cases = [
            (_board(backlight=_PWM()), True),
            (_board(backlight=_Pin()), False),
            (_board(display_drv=_Driver(pin=object(), pwm=True)), True),
            (_board(display_drv=_Driver(pin=object(), pwm=False)), False),
            (_board(display_drv=_Driver(brightness=-1)), False),  # a framebuffer panel, a desktop window
            (_board(display_drv=_Driver()), True),  # a panel command or an OLED's contrast
            (_board(), False),
        ]
        for board, dims in cases:
            with self._with(board):
                self.assertEqual(backlight.can_dim(), dims, board.__dict__)
        with mock.patch.dict(sys.modules):
            sys.modules.pop("board_config", None)
            self.assertFalse(backlight.can_dim())

    def test_a_level_is_saved_and_comes_back_at_start(self):
        pwm = _PWM()
        with self._with(_board(backlight=pwm)):
            self.assertEqual(backlight.level(), backlight.FULL)
            self.assertIsNone(backlight.set_level(30))
            self.assertEqual(pwm.duty, int(0.3 * 0xFFFF))
            pwm.duty = None
            backlight.apply()
            self.assertEqual(pwm.duty, int(0.3 * 0xFFFF))
            backlight.lit(False)
            self.assertEqual(pwm.duty, 0)
            backlight.lit(True)
            self.assertEqual(pwm.duty, int(0.3 * 0xFFFF))
            # Below the floor is the floor; full is the default, so not kept.
            backlight.set_level(1)
            self.assertEqual(backlight.level(), backlight.LOW)
            backlight.set_level(100)
            self.assertNotIn("brightness", (Path(self._dir.name) / "settings.json").read_text())

    def test_other_settings_stay_in_the_file(self):
        (Path(self._dir.name) / "settings.json").write_text('{"webrepl": false}')
        with self._with(_board(backlight=_PWM())):
            backlight.set_level(50)
        text = (Path(self._dir.name) / "settings.json").read_text()
        self.assertIn('"webrepl": false', text)
        self.assertIn('"brightness": 50', text)

    def test_a_plain_pin_goes_on_and_off_only(self):
        pin = _Pin()
        with self._with(_board(backlight=pin)):
            backlight.lit(False)
            self.assertEqual(pin.on, 0)
            backlight.lit(True)
            self.assertEqual(pin.on, 1)

    def test_a_driver_is_set_through_its_brightness(self):
        drv = _Driver(pin=object(), pwm=True)
        with self._with(_board(display_drv=drv)):
            backlight.set_level(60)
            backlight.lit(False)
            self.assertEqual(drv.brightness, 0.0)
            backlight.lit(True)
            self.assertAlmostEqual(drv.brightness, 0.6)


if __name__ == "__main__":
    unittest.main()
