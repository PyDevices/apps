# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The laptop's mouse, touchscreen and keys on a board: where a point in the
cast's picture lands on the panel, and how it reaches the app's own devices."""
import os
import sys
import types
import unittest

import _paths  # noqa: F401  castdisplay and omnipython first on the path

import inputevents as events  # noqa: E402
import keycodes as keys  # noqa: E402
from appdev import Keyboard, Touch  # noqa: E402

from castdisplay import uibcinput  # noqa: E402

HERE = os.path.dirname(__file__)

# a 720x720 panel in a 1280x720 stream sits at x 280..999
BOX, PANEL = (280, 0, 720, 720), (720, 720)


def mouse(buttons, dx=0, dy=0):
    return bytes([0x28, buttons, dx & 255, dy & 255, 0, 0])


def keyboard(*usages, mods=0):
    return bytes([0x29, mods, 0] + list(usages) + [0] * (6 - len(usages)))


class MappingTest(unittest.TestCase):
    def setUp(self):
        self.u = uibcinput.UibcInput(1280, 720, box=BOX, panel=PANEL)

    def test_the_cursor_starts_in_the_middle_of_the_picture(self):
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ((360, 360),))

    def test_the_picture_is_scaled_back_to_the_panel(self):
        u = uibcinput.UibcInput(1280, 720, box=(40, 0, 1200, 720), panel=(800, 480))
        u.feed("hid_mouse", mouse(0, 0, 0))
        u.cx, u.cy = 40 + 600, 360
        u.feed("hid_mouse", mouse(1))
        self.assertEqual(u.read_points(), ((400, 240),))

    def test_a_drag_is_a_touch_that_moves_while_the_button_is_held(self):
        self.u.feed("hid_mouse", mouse(1))
        self.u.feed("hid_mouse", mouse(1, 10, -20))
        self.assertEqual(self.u.read_points(), ((375, 330),))
        self.u.feed("hid_mouse", mouse(0))
        self.assertEqual(self.u.read_points(), ())

    def test_the_deltas_are_scaled_up(self):
        self.u.feed("hid_mouse", mouse(0, 10, 0))
        self.assertEqual((self.u.cx, self.u.cy), (640 + 15, 360))

    def test_the_cursor_stays_inside_the_picture(self):
        for _ in range(20):
            self.u.feed("hid_mouse", mouse(0, 100, 100))
        self.assertEqual((self.u.cx, self.u.cy), (999, 719))
        for _ in range(40):
            self.u.feed("hid_mouse", mouse(0, -100, -100))
        self.assertEqual((self.u.cx, self.u.cy), (280, 0))
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ((0, 0),))

    def test_a_homing_burst_goes_to_the_corner_of_the_picture(self):
        self.u.feed("hid_mouse", mouse(0, 50, 50))
        self.u.feed("hid_mouse", mouse(0, -128, -128))
        self.assertEqual((self.u.cx, self.u.cy), (280, 0))
        whole = uibcinput.UibcInput(1280, 720)
        whole.feed("hid_mouse", mouse(0, -128, -128))
        self.assertEqual((whole.cx, whole.cy), (0, 0))

    def test_outside_the_picture_is_dropped(self):
        self.u.cx = 100                 # in the black bar on the left
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ())
        self.u.cx = 1000                # the first column past the picture
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ())
        self.u.cx = 999
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ((719, 360),))

    def test_a_click_between_two_reads_still_touches_once(self):
        self.u.feed("hid_mouse", mouse(1))
        self.u.feed("hid_mouse", mouse(0))
        self.assertEqual(self.u.read_points(), ((360, 360),))
        self.assertEqual(self.u.read_points(), ())

    def test_fingers_land_through_the_box_too(self):
        self.u.feed("hid_multi_touch_descriptor", uibcinput_touch())
        self.u.feed("hid_multi_touch", finger_report(1, 16384, 8192))
        self.assertEqual(self.u.read_points(), ((360, 180),))   # half the stream's width is the panel's middle
        self.u.feed("hid_multi_touch", finger_report(1, 0, 0))
        self.assertEqual(self.u.read_points(), ())                  # the black bar
        self.u.feed("hid_multi_touch", finger_report(0, 0, 0))
        self.assertEqual(self.u.read_points(), ())

    def test_the_panel_still_comes_first(self):
        self.u.local_touch = lambda: ((5, 5),)
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ((5, 5),))


def uibcinput_touch():
    return bytes.fromhex(
        "050d 0904 a101 8513 0922 a102 15 00 25 01 75 01 95 01 09 42 81 02 75 07 81 03 "
        "09 51 75 08 81 02 05 01 26 ff 7f 75 10 09 30 81 02 09 31 81 02 05 0d c0 c0".replace(" ", ""))


def finger_report(tip, x, y):
    return bytes([0x13, tip, 1]) + x.to_bytes(2, "little") + y.to_bytes(2, "little")


class KeyEventsTest(unittest.TestCase):
    def setUp(self):
        self.u = uibcinput.UibcInput(1280, 720)

    def seen(self):
        return [(e.type, e.key, e.mod) for e in self.u.key_events()]

    def test_a_key_down_and_up(self):
        self.u.feed("hid_keyboard", keyboard(0x04))
        self.u.feed("hid_keyboard", keyboard())
        self.assertEqual(self.seen(), [(events.KEYDOWN, keys.K_a, 0), (events.KEYUP, keys.K_a, 0)])
        self.assertEqual(self.seen(), [])

    def test_a_modifier_comes_first_and_marks_the_keys_after_it(self):
        self.u.feed("hid_keyboard", keyboard(0x04, mods=0x02))
        self.assertEqual(self.seen(), [(events.KEYDOWN, keys.K_LSHIFT, keys.KMOD_LSHIFT),
                                       (events.KEYDOWN, keys.K_a, keys.KMOD_LSHIFT)])

    def test_the_remote_types_arrow_keys(self):
        self.u.feed("hid_remote_descriptor", bytes.fromhex("050c0901a101852a1500 26ff03 1900 2aff03 7510 9501 8100 c0".replace(" ", "")))
        self.u.feed("hid_remote", bytes([0x2A, 0x42, 0]))
        self.assertEqual(self.seen(), [(events.KEYDOWN, keys.K_UP, 0)])


class FakeDisplay:
    width, height = 720, 720


class FakeApp:
    """What the board's appdev.App holds: a touch screen of its own, and devices registered."""

    def __init__(self, panel_touch=()):
        self.touch_dev = Touch(lambda: panel_touch, display=FakeDisplay())
        self.registered = []

    def register(self, dev):
        self.registered.append(dev)

    def unregister(self, dev):
        self.registered.remove(dev)


def poll(dev):
    return [(e.type, tuple(e.pos)) for e in dev.poll() if hasattr(e, "pos")]


class AppTest(unittest.TestCase):
    def setUp(self):
        self.u = uibcinput.UibcInput(1280, 720, box=BOX, panel=PANEL)
        self.app = FakeApp()
        self.u.attach(self.app)

    def test_a_click_reaches_the_touch_screen_device_and_lets_go(self):
        touch = self.app.touch_dev
        self.assertEqual(poll(touch), [])
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(poll(touch), [(events.MOUSEBUTTONDOWN, (360, 360))])
        self.u.feed("hid_mouse", mouse(1, 4, 0))
        self.assertEqual(poll(touch), [(events.MOUSEMOTION, (366, 360))])
        self.u.feed("hid_mouse", mouse(0))
        self.assertEqual(poll(touch), [(events.MOUSEBUTTONUP, (366, 360))])
        self.assertEqual(poll(touch), [])

    def test_the_panel_works_as_before(self):
        self.app.touch_dev._read = lambda: ((10, 20),)
        self.assertEqual(poll(self.app.touch_dev), [(events.MOUSEBUTTONDOWN, (10, 20))])

    def test_keys_arrive_on_a_keyboard(self):
        (kb,) = self.app.registered
        self.assertIsInstance(kb, Keyboard)
        self.u.feed("hid_keyboard", keyboard(0x28))
        self.assertEqual([(e.type, e.key) for e in kb.poll()], [(events.KEYDOWN, 13)])

    def test_detach_gives_everything_back(self):
        poll_was = Touch.poll
        self.u.detach()
        self.assertEqual(self.app.registered, [])
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(poll(self.app.touch_dev), [])
        self.assertIs(type(self.app.touch_dev).poll, poll_was)
        self.assertNotIn("poll", vars(self.app.touch_dev))


class NoTouchTest(unittest.TestCase):
    def test_a_board_without_a_touch_screen_still_gets_keys(self):
        app = FakeApp()
        app.touch_dev = None
        u = uibcinput.UibcInput(1280, 720)
        self.assertFalse(u.attach(app))
        self.assertEqual(len(app.registered), 1)


class ReleaseKeyTest(unittest.TestCase):
    CTRL, ALT, SHIFT = 0x01, 0x04, 0x02

    def setUp(self):
        self.u = uibcinput.UibcInput(1280, 720, box=BOX, panel=PANEL)
        self.released = []
        self.u.on_release = lambda: self.released.append(1)

    def press(self, *steps):
        for mods, usages in steps:
            self.u.feed("hid_keyboard", keyboard(*usages, mods=mods))

    def test_ctrl_and_alt_pressed_together_and_let_go_release(self):
        self.press((self.CTRL, ()), (self.CTRL | self.ALT, ()), (self.ALT, ()), (0, ()))
        self.assertEqual(self.released, [1])
        self.assertTrue(self.u.released)

    def test_the_first_key_up_is_enough(self):
        # what Windows sends: Ctrl, Ctrl+Alt, Alt, and never the report with both up
        self.press((self.CTRL, ()), (self.CTRL | self.ALT, ()), (self.ALT, ()))
        self.assertEqual(self.released, [1])

    def test_the_key_windows_still_reports_held_is_left_out(self):
        self.press((self.CTRL, ()), (self.CTRL | self.ALT, ()), (self.ALT, ()))
        self.u.key_events()
        self.press((self.ALT, (0x04,)), (self.ALT, ()))
        self.assertEqual([(e.type, e.key, e.mod) for e in self.u.key_events()],
                         [(events.KEYDOWN, keys.K_a, 0), (events.KEYUP, keys.K_a, 0)])
        self.assertEqual(self.u.keys, set())

    def test_once_windows_reports_it_up_it_counts_again(self):
        self.press((self.CTRL, ()), (self.CTRL | self.ALT, ()), (self.ALT, ()), (0, ()))
        self.u.key_events()
        self.press((self.ALT, (0x04,)))
        self.assertEqual([e.key for e in self.u.key_events()], [keys.K_LALT, keys.K_a])

    def test_the_right_hand_keys_count_too(self):
        self.press((0x10, ()), (0x10 | 0x40, ()), (0, ()))
        self.assertEqual(self.released, [1])

    def test_it_waits_for_the_keys_to_come_up(self):
        self.press((self.CTRL | self.ALT, ()))
        self.assertEqual(self.released, [])

    def test_ctrl_alt_with_another_key_is_the_apps(self):
        self.press((self.CTRL | self.ALT, ()), (self.CTRL | self.ALT, (0x07,)), (self.CTRL | self.ALT, ()), (0, ()))
        self.assertEqual(self.released, [])

    def test_ctrl_or_alt_alone_does_nothing(self):
        self.press((self.CTRL, ()), (0, ()), (self.ALT, ()), (0, ()), (self.CTRL | self.SHIFT, ()), (0, ()))
        self.assertEqual(self.released, [])

    def test_ctrl_alt_shift_is_not_it(self):
        self.press((self.CTRL | self.ALT | self.SHIFT, ()), (0, ()))
        self.assertEqual(self.released, [])

    def test_letting_go_lifts_a_held_click(self):
        self.u.feed("hid_mouse", mouse(1))
        self.press((self.CTRL | self.ALT, ()), (0, ()))
        self.assertEqual(self.u.buttons, 0)
        self.assertEqual(self.u.read_points(), ())

    def test_it_lets_go_once(self):
        self.press((self.CTRL | self.ALT, ()), (0, ()), (self.CTRL | self.ALT, ()), (0, ()))
        self.assertEqual(self.released, [1])


class MouseOffTest(unittest.TestCase):
    """After Ctrl+Alt the mouse is off until a new session; the rest still works."""

    def setUp(self):
        self.u = uibcinput.UibcInput(1280, 720, box=BOX, panel=PANEL)
        self.u.feed("hid_multi_touch_descriptor", uibcinput_touch())
        self.u.feed("hid_mouse", mouse(0, 10, 10))
        self.u.feed("hid_keyboard", keyboard(mods=0x05))
        self.u.feed("hid_keyboard", keyboard())
        self.u.key_events()

    def test_moves_are_ignored(self):
        at = (self.u.cx, self.u.cy)
        self.u.feed("hid_mouse", mouse(0, 40, -30))
        self.u.feed("hid_mouse", mouse(0, -128, -128))   # Windows' homing burst too
        self.assertEqual((self.u.cx, self.u.cy), at)

    def test_clicks_are_not_touches(self):
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(self.u.read_points(), ())
        self.u.feed("hid_mouse", mouse(0))
        self.assertEqual(self.u.read_points(), ())

    def test_keys_still_arrive(self):
        self.u.feed("hid_keyboard", keyboard(0x04))
        self.u.feed("hid_keyboard", keyboard())
        self.assertEqual([(e.type, e.key) for e in self.u.key_events()],
                         [(events.KEYDOWN, keys.K_a), (events.KEYUP, keys.K_a)])

    def test_the_touchscreen_still_touches(self):
        self.u.feed("hid_multi_touch", finger_report(1, 0x4000, 0x4000))
        self.assertEqual(len(self.u.read_points()), 1)

    def test_a_new_session_turns_it_back_on(self):
        self.u.released = False
        self.u.feed("hid_mouse", mouse(1))
        self.assertEqual(len(self.u.read_points()), 1)


class DrawOnAttachTest(unittest.TestCase):
    """attach() draws the cursor where the app draws with LVGL: appdev's LVGL
    driver loaded. The firmware's own lvgl is not in sys.modules."""

    def setUp(self):
        self.saved = {k: sys.modules.get(k) for k in ("appdev.lvgl", "lvgl")}
        lv = types.ModuleType("lvgl")
        lv.display_get_default = lambda: "the display"
        sys.modules["lvgl"] = lv

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_it_is_drawn_when_the_app_uses_lvgl(self):
        sys.modules["appdev.lvgl"] = types.ModuleType("appdev.lvgl")
        u = uibcinput.UibcInput(1280, 720)
        u.attach(FakeApp())
        self.assertEqual(u._disp, "the display")

    def test_it_is_not_drawn_when_the_app_does_not(self):
        sys.modules.pop("appdev.lvgl", None)
        u = uibcinput.UibcInput(1280, 720)
        u.attach(FakeApp())
        self.assertIsNone(u._disp)


class FakeCursor:
    made = []

    def __init__(self, disp):
        self.disp, self.shown, self.at, self.gone = disp, False, None, False
        FakeCursor.made.append(self)

    def move(self, x, y):
        self.at, self.shown = (x, y), True

    def hide(self):
        self.shown = False

    def delete(self):
        self.gone = True


class CursorTest(unittest.TestCase):
    def setUp(self):
        FakeCursor.made = []
        self.cursor_was, self.since_was = uibcinput.Cursor, uibcinput._since
        uibcinput.Cursor = FakeCursor
        self.idle = 0
        uibcinput._since = lambda then: self.idle
        self.u = uibcinput.UibcInput(1280, 720, box=BOX, panel=PANEL)
        self.u.draw_on("display")

    def tearDown(self):
        uibcinput.Cursor, uibcinput._since = self.cursor_was, self.since_was

    def test_nothing_is_drawn_until_the_mouse_moves(self):
        self.u.laptop_points()
        self.assertEqual(FakeCursor.made, [])

    def test_the_cursor_follows_the_mouse_on_the_panel(self):
        self.u.feed("hid_mouse", mouse(0, 20, 0))
        self.u.laptop_points()
        (c,) = FakeCursor.made
        self.assertEqual((c.disp, c.shown, c.at), ("display", True, (390, 360)))
        self.u.feed("hid_mouse", mouse(0, 0, -10))
        self.u.laptop_points()
        self.assertEqual(c.at, (390, 345))

    def test_it_hides_after_a_few_idle_seconds_and_returns_on_a_move(self):
        self.u.feed("hid_mouse", mouse(0, 5, 5))
        self.u.laptop_points()
        (c,) = FakeCursor.made
        self.idle = 3001
        self.u.laptop_points()
        self.assertFalse(c.shown)
        self.idle = 0
        self.u.feed("hid_mouse", mouse(0, 5, 5))
        self.u.laptop_points()
        self.assertTrue(c.shown)

    def test_letting_go_hides_it_and_moves_do_not_bring_it_back(self):
        self.u.feed("hid_mouse", mouse(0, 5, 5))
        self.u.laptop_points()
        (c,) = FakeCursor.made
        self.u.release()
        self.u.laptop_points()
        self.assertFalse(c.shown)
        self.u.feed("hid_mouse", mouse(0, 5, 5))
        self.u.laptop_points()
        self.assertFalse(c.shown)

    def test_no_display_means_no_cursor(self):
        u = uibcinput.UibcInput(1280, 720)
        u.feed("hid_mouse", mouse(0, 5, 5))
        u.laptop_points()
        self.assertEqual(FakeCursor.made, [])

    def test_detach_removes_it(self):
        self.u.feed("hid_mouse", mouse(0, 5, 5))
        self.u.laptop_points()
        self.u.detach()
        self.assertTrue(FakeCursor.made[0].gone)


if __name__ == "__main__":
    unittest.main()
