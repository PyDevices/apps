# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The MP3 player's controls fit each screen, its songs run into each other,
and its spectrum stays under an overlay."""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lib"))


def _mp3():
    """apps.mp3 with its screen-side imports stood in for: what's tested
    here needs no display."""
    fakes = {name: mock.MagicMock() for name in ("lvgl", "multimer", "spectrum", "appkit", "touchkit")}
    with mock.patch.dict(sys.modules, fakes):
        sys.modules.pop("apps.mp3", None)
        from apps import mp3
    return mp3


def _overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


class LayoutTest(unittest.TestCase):
    # The app area under the status bar on 320 x 240, 480 x 320 and
    # 800 x 480 displays, and a tall 320 x 480 one.
    AREAS = ((320, 182), (480, 280), (800, 440), (320, 422))

    def test_the_controls_fit_and_leave_the_spectrum_room(self):
        mp3 = _mp3()
        names = ("prev", "play", "next", "down", "volume", "up")
        for w, h in self.AREAS:
            at = mp3.layout(w)
            for name in names:
                x, y, bw, bh = at[name]
                self.assertTrue(x >= 0 and x + bw <= w, "%s runs off a %d-wide screen: %r" % (name, w, at[name]))
                self.assertLess(y + bh, at["title"], "%s at %d wide" % (name, w))
            for i, a in enumerate(names):
                for b in names[i + 1 :]:
                    self.assertFalse(_overlap(at[a], at[b]), "%s and %s overlap at %d wide" % (a, b, w))
            self.assertGreaterEqual(h - at["top"], mp3.MIN_H, "no room for the spectrum at %d x %d" % (w, h))


class _Ring:
    def __init__(self, room):
        self.data = bytearray()
        self.room = room

    def write(self, buf):
        n = min(len(buf), self.room - len(self.data))
        self.data += bytes(buf[:n])
        return n

    def level(self):
        return len(self.data)

    def play(self, n):
        del self.data[:n]


class _Decoder:
    """Songs of a few buffers each; ``file`` is the song's name."""

    def __init__(self, songs, file):
        self.songs = songs
        self.file = file
        self.at = 0

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        if name == "file":
            object.__setattr__(self, "at", 0)


class _Audiocore:
    @staticmethod
    def get_buffer(dec):
        bufs = dec.songs[dec.file]
        if dec.at >= len(bufs):
            return 0, b""
        dec.at += 1
        return (0 if dec.at == len(bufs) else 1), bufs[dec.at - 1]


class QueueTest(unittest.TestCase):
    def _queue(self, songs, order, room=64):
        mp3 = _mp3()
        dec = _Decoder(songs, order[0])
        ring = _Ring(room)
        left = list(order[1:])

        def following():
            if not left:
                return None
            dec.file = left.pop(0)
            return dec.file

        return mp3.Queue(_Audiocore, dec, ring, following), ring

    def test_a_song_that_ends_runs_straight_into_the_next(self):
        q, ring = self._queue({"a": [b"aaaa", b"aa"], "b": [b"bbb"]}, ["a", "b"])
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aaaaaabbb")
        self.assertEqual(q.starts, [(6, "b")])
        self.assertTrue(q.stopped)

    def test_a_full_ring_holds_the_rest_for_the_next_feed(self):
        q, ring = self._queue({"a": [b"aaaa", b"aa"], "b": [b"bbb"]}, ["a", "b"], room=5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aaaaa")
        ring.play(5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"abbb")

    def test_a_song_with_nothing_in_it_stops_the_queue(self):
        q, ring = self._queue({"a": [b"aa"], "e": [], "b": [b"bb"]}, ["a", "e", "b"])
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aa")
        self.assertTrue(q.stopped)


try:
    import pygraphics  # noqa: F401
except ImportError:
    pygraphics = None


class _Display:
    width, height = 64, 48

    def __init__(self):
        self.blits = 0

    def blit_rect(self, buf, x, y, w, h):
        self.blits += 1


class _Levels:
    bands = 8

    def __init__(self, level=0.5):
        self.level = level
        self.closed = False

    def levels(self, t):
        return [self.level] * self.bands

    def close(self):
        self.closed = True


class _App:
    def every(self, callback, period=None):
        return mock.MagicMock()


@unittest.skipIf(pygraphics is None, "the spectrum draws with pygraphics")
class CoveredMeterTest(unittest.TestCase):
    def _meter(self):
        from spectrum import analyzer

        d = _Display()
        m = analyzer.Spectrum(d, _Levels(), bands=8, height=24, y=24)
        m.start(_App())
        return analyzer, d, m

    def test_the_meter_draws_nothing_while_covered_and_repaints_after(self):
        analyzer, d, m = self._meter()
        covered = [True]
        m.covered = lambda: covered[0]
        d.blits = 0
        for _ in range(5):
            m.tick()
        self.assertEqual(d.blits, 0, "the meter drew under an overlay")
        covered[0] = False
        m.tick()
        self.assertEqual(d.blits, 0, "the meter drew before LVGL had redrawn what the overlay covered")
        m._covered_at -= analyzer.UNCOVER_MS
        m.tick()
        self.assertGreater(d.blits, 0, "the meter didn't paint itself again")

    def test_a_new_source_closes_the_old_one_and_keeps_the_view(self):
        _, _, m = self._meter()
        old, view = m.source, m.view
        new = _Levels(0.2)
        m.set_source(new)
        self.assertTrue(old.closed)
        self.assertIs(m.source, new)
        self.assertIs(m.view, view)


if __name__ == "__main__":
    unittest.main()
