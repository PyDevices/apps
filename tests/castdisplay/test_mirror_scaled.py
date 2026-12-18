# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""A panel's picture scaled to a TV's size, and what opens a send to a cast.target."""
import os
import sys
import time
import types
import unittest

import _paths  # noqa: F401  castdisplay and omnipython first on the path


class FakeOut:
    """castio's Cast or Rtsp with offered YUV420 frames: two buffers in turn."""

    def __init__(self, w, h, **kw):
        self.w, self.h, self.kw = w, h, kw
        self.bufs = [bytearray(w * h * 3 // 2), bytearray(w * h * 3 // 2)]
        self.i = 0
        self.offers = 0
        self.started = False
        self.closed = False

    def start(self, *a):
        self.started = True

    def buffer(self):
        return memoryview(self.bufs[self.i])

    def offer(self):
        self.offers += 1
        self.i ^= 1
        return True

    def stats(self):
        return {"offers": self.offers}

    def close(self):
        self.closed = True


castio = types.ModuleType("castio")
castio.Cast = type("Cast", (FakeOut,), {})
castio.Rtsp = type("Rtsp", (FakeOut,), {})
ppa = types.ModuleType("pixelops")
ppa.YUV420 = 21
ppa.calls = []
ppa.srm = lambda *a, **kw: ppa.calls.append((a, kw)) or True
sys.modules["castio"] = castio
sys.modules["pixelops"] = ppa

from castdisplay import endpoints, mirror  # noqa: E402


class Panel:
    def __init__(self, w, h, stride=None):
        self.width, self.height = w, h
        self.stride = (stride or w) * 2
        self.buf = bytearray(self.stride * h)

    def framebuffers(self):
        return (memoryview(self.buf), None, len(self.buf), self.stride)

    def blit_rect(self, buf, x, y, w, h):
        pass

    def fill_rect(self, x, y, w, h, c):
        pass

    def flush_rect(self, x, y, w, h):
        pass


def wait_offers(m, n):
    give_up = time.time() + 2
    while m.out.offers < n and time.time() < give_up:
        time.sleep(0.01)


class FitTest(unittest.TestCase):
    def test_square_panel_sits_in_the_middle(self):
        self.assertEqual(mirror.fit(720, 720, 1280, 720), (280, 0, 720, 720))

    def test_wide_panel_scales_up(self):
        self.assertEqual(mirror.fit(800, 480, 1280, 720), (40, 0, 1200, 720))

    def test_whole_sixteenths_and_even_corners(self):
        x, y, w, h = mirror.fit(1024, 600, 1280, 720)
        self.assertEqual((w, h), (1216, 712))  # 19/16
        self.assertEqual((x % 2, y % 2, w % 2, h % 2), (0, 0, 0, 0))

    def test_too_big(self):
        with self.assertRaises(ValueError):
            mirror.fit(4000, 4000, 160, 90)


class ScaledMirrorTest(unittest.TestCase):
    def setUp(self):
        ppa.calls.clear()

    def test_frames_are_scaled_into_the_box(self):
        panel = Panel(720, 720)
        m = mirror.mirror_scaled(panel, kind="rtsp", fps=50)
        try:
            self.assertTrue(m.out.started)
            self.assertTrue(m.out.kw["yuv420"])
            wait_offers(m, 1)
            # one clear of the first buffer, then the picture into its box
            (clear, _), (a, kw) = ppa.calls[:2]
            self.assertEqual((clear[1], clear[2], clear[4], clear[5]), (16, 16, 1280, 720))
            self.assertEqual((a[1], a[2]), (720, 720))
            self.assertEqual((kw["x"], kw["y"], kw["w"], kw["h"]), (280, 0, 720, 720))
            self.assertIsNone(kw["src_rect"])
            # nothing drawn: no new frame
            time.sleep(0.1)
            self.assertEqual(m.out.offers, 1)
            # a draw: one more, into the other buffer, which is cleared first too
            panel.fill_rect(0, 0, 8, 8, 0)
            wait_offers(m, 2)
            self.assertEqual(len(ppa.calls), 4)
            # both are clear now: a third frame is one call
            panel.fill_rect(0, 0, 8, 8, 0)
            wait_offers(m, 3)
            self.assertEqual(len(ppa.calls), 5)
        finally:
            m.close()
        self.assertTrue(m.out.closed)
        # the panel has its own drawing calls back
        self.assertIs(panel.fill_rect.__func__, Panel.fill_rect)

    def test_padded_rows_read_the_picture_only(self):
        m = mirror.mirror_scaled(Panel(800, 480, stride=832), kind="rtsp", fps=50)
        try:
            wait_offers(m, 1)
            a, kw = ppa.calls[1]
            self.assertEqual(a[1], 832)
            self.assertEqual(kw["src_rect"], (0, 0, 800, 480))
        finally:
            m.close()

    def test_miracast_needs_a_sink(self):
        with self.assertRaises(ValueError):
            mirror.mirror_scaled(Panel(720, 720), kind="roku")


class InputTest(unittest.TestCase):
    """The laptop's mouse and keys reach the app on the panel."""

    def test_clicks_land_on_the_panel_through_the_box(self):
        m = mirror.mirror_scaled(Panel(800, 480), kind="rtsp", fps=50)
        try:
            self.assertEqual((m.uibc.box, m.uibc.panel), ((40, 0, 1200, 720), (800, 480)))
            m.uibc.cx, m.uibc.cy = 40 + 600, 360        # the middle of the picture
            m.uibc.feed("hid_mouse", bytes([0x28, 1, 0, 0, 0, 0]))
            self.assertEqual(m.uibc.read_points(), ((400, 240),))
            m.uibc.cx = 10                              # in the black bar
            self.assertEqual(m.uibc.read_points(), ())
        finally:
            m.close()

    def test_a_windows_session_takes_input_and_is_offered_all_of_it(self):
        from castdisplay import micecast

        made = []

        class Session:
            def __init__(self, sink, **kw):
                made.append((self, kw))

            def run(self, make, **kw):
                return "done"

            def let_go_of_pointer(self):
                pass

        real, micecast.Session = micecast.Session, Session
        sys.modules["castdisplay.castfast"] = types.ModuleType("castdisplay.castfast")
        try:
            m = mirror.mirror_scaled(Panel(720, 720), "192.0.2.7", kind="windows", fps=50)
            try:
                give_up = time.time() + 2
                while not made and time.time() < give_up:
                    time.sleep(0.01)
                s, kw = made[0]
                self.assertEqual(kw["on_input"], m.uibc.feed)
                self.assertEqual(s.hidc_caps, micecast.HIDC_ALL)
                self.assertEqual(s.hidc_caps.count("/USB"), 5)
                while m.uibc.on_release is None and time.time() < give_up:
                    time.sleep(0.01)
                self.assertEqual(m.uibc.on_release, s.let_go_of_pointer)   # Ctrl+Alt reaches Windows
            finally:
                m.close()
        finally:
            micecast.Session = real
            del sys.modules["castdisplay.castfast"]

    def test_a_failed_attach_closes_the_sound_and_waits_for_the_session(self):
        import appdev
        from castdisplay import micecast, uibcinput

        opened = []

        class Cast(FakeOut):
            def __init__(self, *a, **kw):
                FakeOut.__init__(self, *a, **kw)
                opened.append(self)

        class Session:
            def __init__(self, sink, **kw):
                pass

            def run(self, make, **kw):
                return "done"

            def let_go_of_pointer(self):
                pass

        detached = []
        feeds = []

        class Feed:
            def __init__(self, **kw):
                feeds.append(self)
                self.closed = False

            def close(self):
                self.closed = True

        started = []
        ended = []

        class Session(Session):
            def run(self, make, stop=None, **kw):
                started.append(True)
                while not stop():
                    time.sleep(0.01)
                ended.append(True)
                return "stopped"

        def attach(self, app):
            give_up = time.time() + 2       # the session is up before the attach fails
            while not started and time.time() < give_up:
                time.sleep(0.01)
            raise RuntimeError("no touch device")

        saved = (castio.Cast, micecast.Session, appdev.App.current, uibcinput.UibcInput.attach, uibcinput.UibcInput.detach)
        castio.Cast, micecast.Session = Cast, Session
        appdev.App.current = staticmethod(lambda: object())
        uibcinput.UibcInput.attach = attach
        uibcinput.UibcInput.detach = lambda self: detached.append(self)
        fake = types.ModuleType("castdisplay.castfast")
        fake.TapFeed = Feed
        sys.modules["castdisplay.castfast"] = fake
        try:
            with self.assertRaises(RuntimeError):
                mirror.mirror_scaled(Panel(720, 720), "192.0.2.7", kind="windows", fps=50, audio=True)
        finally:
            castio.Cast, micecast.Session, appdev.App.current, uibcinput.UibcInput.attach, uibcinput.UibcInput.detach = saved
            del sys.modules["castdisplay.castfast"]
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].closed)
        self.assertEqual(len(detached), 1)
        self.assertTrue(feeds[0].closed)
        self.assertEqual(ended, [True])    # close waited for the session thread


class LetGoTest(unittest.TestCase):
    def test_letting_go_waits_for_the_session_loop(self):
        from castdisplay import micecast

        s = micecast.Session("192.0.2.7", name="board")
        self.assertFalse(s._let_go)
        s.let_go_of_pointer()
        self.assertTrue(s._let_go)


class OpenTest(unittest.TestCase):
    def test_unknown_type(self):
        with self.assertRaises(ValueError):
            endpoints.open_mirror({"type": "browser"}, Panel(720, 720))
        with self.assertRaises(ValueError):
            endpoints.open_cast({"type": "browser"})

    def test_rtsp_mirror_is_scaled(self):
        m = endpoints.open_mirror({"type": "rtsp", "host": None, "port": 8554}, Panel(720, 720), fps=50)
        try:
            self.assertIsInstance(m, mirror.ScaledMirror)
            self.assertEqual((m.out.w, m.out.h), (1280, 720))
        finally:
            m.close()


if __name__ == "__main__":
    unittest.main()
