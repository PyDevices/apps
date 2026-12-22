# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The browser mirror as a cast.target endpoint."""
import sys
import types
import unittest
from unittest.mock import Mock, patch

import _paths  # noqa: F401  castdisplay and omnipython first on the path

import endpointkit  # noqa: E402
from castdisplay.endpoints import Mirror  # noqa: E402


class Panel:
    width = 64
    height = 32

    def __init__(self):
        self.buf = bytearray(self.width * self.height * 2)

    def framebuffers(self):
        return (self.buf, None, None, self.width * 2)

    def blit_rect(self, buf, x, y, w, h):
        pass

    def fill_rect(self, x, y, w, h, c):
        pass

    def flush_rect(self, x, y, w, h):
        pass


class NoFrame:
    def framebuffers(self):
        return None


class MirrorTest(unittest.TestCase):
    def setUp(self):
        sys.modules.pop("webrepl_cfg", None)
        self.registry = endpointkit.Registry(store=None)

    def tearDown(self):
        sys.modules.pop("webrepl_cfg", None)

    def provider(self, display=None, **kwargs):
        p = Mirror(display=display or Panel(), port=18765, **kwargs)
        self.registry.register(p)
        self.addCleanup(p.stop)
        return p

    def test_no_password_never_runs_open(self):
        sys.modules["webrepl_cfg"] = types.ModuleType("webrepl_cfg")
        p = self.provider()
        (e,) = p.scan()
        self.assertEqual(e.state, endpointkit.UNAVAILABLE)
        self.assertIn("WebREPL password", e.caps["why"])
        with self.assertRaises(ValueError):
            p.apply(e, True)
        self.assertIsNone(p.server)

    def test_webrepl_password_starts_it(self):
        cfg = types.ModuleType("webrepl_cfg")
        cfg.PASS = "hunter22"
        sys.modules["webrepl_cfg"] = cfg
        panel = Panel()
        plain = panel.blit_rect
        p = self.provider(panel)
        (e,) = p.scan()
        self.assertEqual(e.state, endpointkit.AVAILABLE)
        with patch.dict(sys.modules, {"lvgl": None}):
            p.apply(e, True)
        self.assertEqual(p.server._password, "hunter22")
        self.assertIsNone(p._input)
        (e,) = p.scan()
        self.assertEqual(e.state, endpointkit.CONNECTED)
        self.assertTrue(e.caps["url"].endswith(":18765/display/"), e.caps["url"])  # the display page on the web server
        self.assertNotIn("hunter22", repr(e.caps))
        p.apply(e, False)
        self.assertIsNone(p.server)
        # Letting it go puts the panel's own drawing back.
        self.assertEqual(panel.blit_rect, plain)

    def test_uninitialized_lvgl_keeps_mirror_serving(self):
        server = types.SimpleNamespace(url="http://localhost:18765/display/", close=Mock())
        p = self.provider(password="x")
        (e,) = p.scan()
        with (
            patch("displaydev.remotedisplay.mirror", return_value=server),
            patch.dict(sys.modules, {"lvgl": _Lv}),
            patch.object(_Lv, "is_initialized", return_value=False),
            patch.object(_Lv, "indev_create", wraps=_Lv.indev_create) as create_input,
        ):
            p.apply(e, True)
        create_input.assert_not_called()
        self.assertIsNone(p._input)
        self.assertIs(p.server, server)
        (e,) = p.scan()
        self.assertEqual(e.state, endpointkit.CONNECTED)
        self.assertEqual(e.caps["url"], server.url)
        p.apply(e, False)
        server.close.assert_called_once_with()

    def test_poll_reports_choosing_and_letting_go(self):
        p = self.provider(password="x")
        (e,) = p.scan()
        self.assertIsNone(p.poll())
        p.apply(e, True)
        (e,) = p.poll()
        self.assertEqual(e.state, endpointkit.CONNECTED)
        self.assertTrue(e.caps["url"].startswith("http://"))
        self.assertFalse(e.caps["viewing"])
        self.assertIsNone(p.poll())
        p.apply(e, False)
        (e,) = p.poll()
        self.assertEqual(e.state, endpointkit.AVAILABLE)
        self.assertIsNone(e.caps["url"])

    def test_not_remembered(self):
        self.assertFalse(Mirror.remember)

    def test_remote_display_no_endpoint(self):
        panel = Panel()
        panel.server = types.SimpleNamespace(note=lambda *a: None)
        self.assertEqual(self.provider(panel, password="x").scan(), [])

    def test_no_frame_no_endpoint(self):
        self.assertEqual(self.provider(NoFrame(), password="x").scan(), [])


class _Lv:
    # Enough of lvgl for the mirror's pointer input.
    class KEY:
        ENTER, BACKSPACE, NEXT, ESC, DEL = 10, 8, 9, 27, 127
        UP, DOWN, LEFT, RIGHT, HOME, END = 17, 18, 20, 19, 2, 3

    class INDEV_TYPE:
        POINTER = 1

    class INDEV_STATE:
        RELEASED, PRESSED = 0, 1

    class _Indev:
        def set_type(self, t):
            self.type = t

        def set_read_cb(self, cb):
            self.cb = cb

        def delete(self):
            pass

    @staticmethod
    def is_initialized():
        return True

    @classmethod
    def indev_create(cls):
        return cls._Indev()


class _Data:
    def __init__(self):
        self.point = types.SimpleNamespace(x=0, y=0)
        self.state = None


class PointerTest(unittest.TestCase):
    def test_a_quick_click_is_seen(self):
        from omnipython import events

        queue = [[
            events.Button(events.MOUSEBUTTONDOWN, (40, 50), 1, False, None),
            events.Key(events.KEYDOWN, "return", 13, 0, 0, None),
            events.Button(events.MOUSEBUTTONUP, (40, 50), 1, False, None),
        ]]
        server = types.SimpleNamespace(read=lambda: queue.pop() if queue else [], close=lambda: None)
        pushed = []
        p = Mirror(display=Panel(), push_key=pushed.append, password="x")
        self.addCleanup(p.stop)
        with patch("displaydev.remotedisplay.mirror", return_value=server), patch.dict(sys.modules, {"lvgl": _Lv}):
            p.apply(None, True)
        indev = p._input.indev
        self.assertEqual(indev.type, _Lv.INDEV_TYPE.POINTER)
        seen = []
        for _ in range(3):
            data = _Data()
            indev.cb(indev, data)
            seen.append((data.state, data.point.x, data.point.y))
        self.assertEqual(seen, [(1, 40, 50), (0, 40, 50), (0, 40, 50)])
        self.assertEqual(pushed, [_Lv.KEY.ENTER])


if __name__ == "__main__":
    unittest.main()
