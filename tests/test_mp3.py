# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The MP3 player's controls fit each screen, its songs run into each other,
its spectrum stays under an overlay, and what it holds fits a small heap."""

import os
import sys
import tempfile
import time
import tracemalloc
import unittest
from array import array
from itertools import count
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lib"))


def _mp3():
    """apps.mp3 with its screen-side imports stood in for: what's tested
    here needs no display."""
    fakes = {name: mock.MagicMock() for name in ("lvgl", "spectrum", "applibs.app", "applibs.ui")}
    fakes["multimer"] = mock.MagicMock(ticks_ms=lambda: int(time.monotonic() * 1000), ticks_diff=lambda a, b: a - b)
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
        buf = bytes(buf)
        n = min(len(buf), self.room - len(self.data))
        self.data += buf[:n]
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
    def _queue(self, songs, order, room=64, block=1):
        mp3 = _mp3()
        dec = _Decoder(songs, order[0])
        ring = _Ring(room)
        left = list(order[1:])

        def following():
            if not left:
                return None
            dec.file = left.pop(0)
            return dec.file

        with mock.patch.dict(sys.modules, {"audioutility": None, "audiocore": _Audiocore}):
            reader = mp3._byte_reader()
        return mp3.Queue(reader, dec, ring, following, block), ring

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

    def test_the_queue_prefers_the_byte_reader(self):
        mp3 = _mp3()
        utility = mock.Mock()
        with mock.patch.dict(sys.modules, {"audioutility": utility, "audiocore": _Audiocore}):
            self.assertIs(mp3._byte_reader(), utility.get_buffer)

    def test_a_short_write_resumes_at_the_byte_offset_in_a_typed_block(self):
        block = memoryview(array("h", [-2, 257, 128, -32768]))
        q, ring = self._queue({"a": [block], "b": [b"xy"]}, ["a", "b"], room=5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), bytes(block)[:5])
        ring.play(5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), bytes(block)[5:] + b"xy")
        self.assertEqual(q.starts, [(8, "b")])
        self.assertEqual(q.fed, 10)
        self.assertTrue(q.stopped)

    def test_the_last_part_block_is_filled_so_the_ring_plays_out(self):
        # The output takes whole blocks: left as it was, the tail stayed in
        # the ring, and a song of another format never started.
        q, ring = self._queue({"a": [b"aaaa", b"a"]}, ["a"], room=8, block=4)
        q.feed(1000)
        self.assertTrue(q.stopped)
        self.assertEqual(bytes(ring.data), b"aaaaa\0\0\0")

    def test_a_song_with_nothing_in_it_stops_the_queue(self):
        q, ring = self._queue({"a": [b"aa"], "e": [], "b": [b"bb"]}, ["a", "e", "b"])
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aa")
        self.assertTrue(q.stopped)


class _Out:
    pumped = True
    chunk_ms = 40
    paused = False

    def __init__(self, fmt, **kwargs):
        self.format = fmt

    def __getattr__(self, name):  # play, stop, attach, detach, close, set_volume
        return lambda *args: None


class _PumpModule:
    def __init__(self):
        self.rings = []

    def Ring(self, **kwargs):
        ring = mock.MagicMock()
        ring.write.return_value = 0  # full: the queue stops feeding at once
        ring.level.return_value = 0
        self.rings.append(ring)
        return ring


class _Scope:
    size = (480, 280)
    rect = (0, 40, 480, 280)

    def __init__(self):
        self.root = self.header = mock.MagicMock()
        self.timers = []
        self.repeating = []
        self.followers = {}
        self.closers = []

    def after(self, ms, callback):
        self.timers.append(callback)

    def every(self, ms, callback):
        self.repeating.append(callback)

    def follow(self, role, callback):
        self.followers[role] = callback
        return None

    def on_close(self, callback):
        self.closers.append(callback)


class OutputChangeTest(unittest.TestCase):
    """Another output of the same format reuses the ring and the meter's
    tap. Made again on every change, they carved a small board's heap into
    pieces until the launcher had no room to go home."""

    def _play(self, out=_Out, move=True, pump_mod=None, mp3=None):
        if mp3 is None:
            mp3 = _mp3()
        mp3.ui.button.return_value = (mock.MagicMock(), mock.MagicMock())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(os.path.join(folder.name, "a.mp3"), "wb") as f:
            f.write(b"ID3")
        dec = mock.MagicMock(sample_rate=44100, channel_count=2)
        pump_mod = pump_mod or _PumpModule()
        pump = mock.MagicMock()
        pump.available.return_value = True
        pump.Ring = pump_mod.Ring
        pump.on_board.return_value = True
        levels_for = mock.MagicMock()
        fakes = {
            "audiomp3": mock.MagicMock(MP3Decoder=lambda f: dec),
            "board_peripherals": mock.MagicMock(audio_out=out),
            "audiodev": mock.MagicMock(AudioFormat=lambda rate, channels, bits: mock.Mock(rate=rate, channels=channels), pump=pump),
            "audioutility": None,
            "audiocore": mock.MagicMock(get_buffer=lambda d: (1, b"ab")),
            "spectrum.analyzer": mock.MagicMock(levels_for=levels_for),
            "board_config": mock.MagicMock(),
        }
        scope = _Scope()
        with mock.patch.dict(sys.modules, fakes), mock.patch.dict(os.environ, {"MP3_DIR": folder.name}):
            mp3.main(scope)
            scope.timers.pop(0)(0)  # the first Play
            if move:
                moved = scope.followers["audio.out"]
                moved(None)  # Built-in
                moved(None)  # and back
        return mp3, pump_mod, levels_for, scope

    def test_an_output_change_keeps_the_ring_and_the_tap(self):
        mp3, pump_mod, levels_for, _ = self._play()
        self.assertEqual(len(pump_mod.rings), 1, "each output made another ring")
        self.assertEqual(levels_for.call_count, 1, "each output made another tap")
        self.assertTrue(mp3.state["playing"])

    def test_nowhere_to_play_stops_and_says_so(self):
        # A board with no speaker of its own: letting go of the Bluetooth
        # speaker leaves no output, and opening one raises.
        mp3 = _mp3()
        mp3.ui.button.return_value = (mock.MagicMock(), mock.MagicMock())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(os.path.join(folder.name, "a.mp3"), "wb") as f:
            f.write(b"ID3")
        dec = mock.MagicMock(sample_rate=44100, channel_count=2)
        outputs = [_Out]

        def audio_out(fmt, **kwargs):
            if not outputs:
                raise OSError("no audio output chosen")
            return outputs.pop()(fmt, **kwargs)

        fakes = {
            "audiomp3": mock.MagicMock(MP3Decoder=lambda f: dec),
            "board_peripherals": mock.MagicMock(audio_out=audio_out),
            "audiodev": mock.MagicMock(AudioFormat=lambda rate, channels, bits: mock.Mock(rate=rate, channels=channels)),
            "audiocore": None,
            "audioutility": None,
            "spectrum.analyzer": mock.MagicMock(),
            "board_config": mock.MagicMock(),
        }
        scope = _Scope()
        ticks = []
        scope.every = lambda ms, callback: ticks.append(callback)
        with mock.patch.dict(sys.modules, fakes), mock.patch.dict(os.environ, {"MP3_DIR": folder.name}):
            mp3.main(scope)
            scope.timers.pop(0)(0)  # the first Play
            self.assertTrue(mp3.state["playing"])
            scope.followers["audio.out"](None)  # the speaker let go
            self.assertFalse(mp3.state["playing"])
            self.assertIsNone(mp3.state["out"])
            for tick in ticks:  # the status line's tick keeps saying why
                tick(0)
        status = mp3.ui.status.return_value
        status.set_text.assert_called_with("can't play: no audio output chosen")

    def test_closing_the_app_lets_go_of_the_ring(self):
        mp3, pump_mod, _, scope = self._play()
        for close in scope.closers:
            close()
        pump_mod.rings[0].deinit.assert_called_once_with()
        self.assertIsNone(mp3.state["ring"])


class PrimedRingTest(unittest.TestCase):
    """The ring is full before the pump starts on it. Started empty, a
    Bluetooth speaker began with almost nothing buffered, and the first slow
    decode was heard as a gap."""

    _play = OutputChangeTest._play

    def test_the_ring_is_fed_before_the_output_plays_it(self):
        fed_first = []

        class Out(_Out):
            def play(self, sample):
                fed_first.append(sample.write.called)

        self._play(Out, move=False)
        self.assertEqual(fed_first, [True])

    def test_an_output_off_the_pump_plays_the_song_from_its_start(self):
        played = []

        class Out(_Out):
            pumped = False

            def play(self, sample):
                played.append(sample)

        mp3, pump_mod, _, _ = self._play(Out, move=False)
        ring = pump_mod.rings[0]
        ring.clear.assert_called_once_with()
        self.assertIsNone(mp3.state["queue"])
        self.assertEqual(played, [ring, mp3.state["song"]])
        self.assertEqual(mp3.state["fed"], mp3.state["i"])
        # Opened again: the ring had taken the decoder past the start.
        self.assertNotIsInstance(mp3.state["song"].file, mock.MagicMock)


class _DeepSink(_PumpModule):
    """A ring whose output takes all it's given into a source buffer of
    *capacity* frames, as a Bluetooth speaker's does when a song starts.
    ``full`` makes the ring refuse everything instead."""

    def __init__(self, capacity=36000, full=False):
        _PumpModule.__init__(self)
        self.capacity = capacity
        self.full = full
        self.taken = 0  # bytes, four to a stereo frame
        self.playing = False

    def Ring(self, **kwargs):
        ring = _PumpModule.Ring(self, **kwargs)

        def write(buf):
            if self.full:
                return 0
            if self.playing:
                self.taken += len(buf)
            return len(buf)

        ring.write.side_effect = write
        return ring

    def out(self):
        sink = self

        class Transport:
            c_sink_lead_ms = 150

            def stats(self):
                return {"capacity": sink.capacity, "buffered": sink.taken // 4}

        class Out(_Out):
            transport = Transport()

            def play(self, sample):
                sink.playing = True

        return Out


class StartAheadTest(unittest.TestCase):
    """A song's start decodes on until a Bluetooth speaker's source is
    mostly full. It started with the ring's third of a second, and the
    app's first draws outlasted it: silence went into the stream."""

    _play = OutputChangeTest._play

    def test_the_source_is_mostly_full_before_play_returns(self):
        sink = _DeepSink()
        mp3 = _mp3()
        # Give each pass 10 ms so a busy host can't exhaust the player's second.
        with mock.patch.object(mp3.multimer, "ticks_ms", side_effect=count(step=10)):
            self._play(sink.out(), move=False, pump_mod=sink, mp3=mp3)
        self.assertGreaterEqual(sink.taken // 4, 36000 * 3 // 4)
        self.assertLess(sink.taken // 4, 36000)

    def test_a_source_that_never_fills_gives_up_in_time(self):
        sink = _DeepSink(full=True)
        began = time.monotonic()
        mp3, _, _, _ = self._play(sink.out(), move=False, pump_mod=sink)
        took = time.monotonic() - began
        self.assertGreaterEqual(took, mp3.AHEAD_MS / 1000)
        self.assertLess(took, mp3.AHEAD_MS / 1000 + 1)

    def test_an_output_without_its_own_buffer_is_fed_once(self):
        _, pump_mod, _, _ = self._play(move=False)
        pump_mod.rings[0].write.assert_called_once()


class _CarvedHeap(_PumpModule):
    """A heap in pieces: no ring deeper than *largest* blocks fits."""

    def __init__(self, largest):
        _PumpModule.__init__(self)
        self.largest = largest
        self.asked = []

    def Ring(self, **kwargs):
        self.asked.append(kwargs["capacity"])
        if kwargs["capacity"] > self.largest:
            raise MemoryError("memory allocation failed, allocating %d bytes" % (kwargs["capacity"] * 1024,))
        return _PumpModule.Ring(self, **kwargs)


class CarvedHeapTest(unittest.TestCase):
    """A 2 MB-PSRAM board's heap can be in pieces, with hundreds of KB free
    and no hole as big as the ring. Play then failed inside a timer, and
    the player sat silent with nothing on its screen."""

    _play = OutputChangeTest._play

    def _status(self, mp3):
        return mp3.ui.status.return_value.set_text.call_args[0][0]

    def test_a_shallower_ring_plays_and_says_so(self):
        heap = _CarvedHeap(40)
        mp3, _, _, scope = self._play(move=False, pump_mod=heap)
        full = heap.asked[0]
        self.assertGreater(full, 40)
        self.assertEqual(len(heap.rings), 1)
        self.assertTrue(mp3.state["playing"])
        self.assertTrue(mp3.state["short"])
        self.assertGreaterEqual(heap.asked[-1] * 2, full, "shallower than half the depth")
        self.assertEqual(mp3.state["room"], heap.asked[-1] * 1024)
        for tick in scope.repeating:
            tick(0)
        self.assertIn("low memory", self._status(mp3))

    def test_no_room_at_all_stops_and_says_why(self):
        heap = _CarvedHeap(1)
        mp3, _, _, scope = self._play(move=False, pump_mod=heap)
        self.assertFalse(heap.rings)
        self.assertFalse(mp3.state["playing"])
        self.assertIsNone(mp3.state["queue"])
        title = mp3.ui.label.return_value.set_text.call_args[0][0]
        self.assertIn("Can't play", title)
        self.assertIn("KB", title)
        for tick in scope.repeating:
            tick(0)
        self.assertEqual(self._status(mp3), "can't play")

    def test_a_shallow_ring_is_kept_for_the_next_song(self):
        heap = _CarvedHeap(40)
        mp3, _, _, _ = self._play(move=False, pump_mod=heap)
        asked = len(heap.asked)
        press_next = mp3.ui.button.call_args_list[2][0][2]
        press_next()
        self.assertTrue(mp3.state["playing"])
        self.assertEqual(len(heap.asked), asked, "asked for the full depth again")


class StepInsideAMoveTest(unittest.TestCase):
    """A timer lands between any two bytecodes of code that isn't on a timer
    itself, such as a choice made from the REPL or a task."""

    _play = OutputChangeTest._play

    def test_a_step_inside_an_output_change_plays_nothing_on_the_old_output(self):
        made = []

        class Out(_Out):
            playing = False
            land = None

            def __init__(self, fmt, **kwargs):
                _Out.__init__(self, fmt, **kwargs)
                self.played = []
                made.append(self)

            def play(self, sample):
                self.played.append(sample)

            def stop(self):
                land, Out.land = Out.land, None
                if land is not None:
                    land(0)

        mp3, _, _, scope = self._play(Out, move=False)
        old = made[0]
        before = len(old.played)
        Out.land = scope.repeating[0]  # the feed step, landing in the change
        scope.followers["audio.out"](None)
        self.assertEqual(len(old.played), before,
                         "a song played on the output that was given up")
        self.assertEqual(len(made), 2)
        self.assertTrue(made[1].played, "nothing played on the new output")
        self.assertTrue(mp3.state["playing"])


class _Tap:
    pass


class _TapModule:
    def __init__(self):
        self.held = None

    def Tap(self, **kwargs):
        return _Tap()

    def tap(self, *args):
        if args:
            self.held = args[0]
        return self.held


class TapLevelsTest(unittest.TestCase):
    def _levels(self, mod, **kwargs):
        from spectrum import pump_levels

        pump = mock.MagicMock(Tap=mod.Tap, tap=mod.tap)
        with mock.patch.object(pump_levels, "audioanalysis"), mock.patch.dict(sys.modules, {"audiodev": mock.MagicMock(pump=pump)}):
            return pump_levels.TapLevels(8, 44100, **kwargs)

    def test_closing_takes_its_own_tap_off_the_pump(self):
        mod = _TapModule()
        levels = self._levels(mod)
        self.assertIs(mod.tap(), levels.tap)
        levels.close()
        self.assertIsNone(mod.tap(), "the pump held the tap of a meter that had closed")

    def test_closing_leaves_a_newer_tap_attached(self):
        mod = _TapModule()
        levels = self._levels(mod)
        newer = mod.Tap()
        mod.tap(newer)
        levels.close()
        self.assertIs(mod.tap(), newer)

    def test_closing_leaves_a_tap_it_was_given(self):
        mod = _TapModule()
        shared = mod.Tap()
        mod.tap(shared)
        self._levels(mod, tap=shared).close()
        self.assertIs(mod.tap(), shared)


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



@unittest.skipIf(pygraphics is None, "the spectrum draws with pygraphics")
class PacedMeterTest(unittest.TestCase):
    """A meter whose frames cost more than its period leaves the rest of the
    app at least as much time as it takes."""

    def _run(self, frame_ms, ticks):
        from spectrum import analyzer

        clock = [1000]
        drawn = [0]

        class Slow(_Levels):
            def levels(self, t):  # one frame's whole cost, spent here
                drawn[0] += 1
                clock[0] += frame_ms
                return super().levels(t)

        with mock.patch.object(analyzer, "ticks_ms", lambda: clock[0]):
            m = analyzer.Spectrum(_Display(), Slow(), bands=8, height=24, y=24)
            m.start(_App())
            busy = 0
            for _ in range(ticks):
                start = clock[0]
                m.tick()
                busy += clock[0] - start
                clock[0] += analyzer.FRAME_MS
        return drawn[0], busy, ticks * analyzer.FRAME_MS + busy

    def test_a_slow_meter_takes_at_most_half_the_time(self):
        frames, busy, span = self._run(131, 60)
        self.assertGreater(frames, 1, "the paced meter stopped drawing")
        self.assertLessEqual(busy, span // 2 + 131, "the meter took %d of %d ms" % (busy, span))

    def test_a_fast_meter_draws_every_period(self):
        frames, _, _ = self._run(5, 30)
        self.assertEqual(frames, 30)

@unittest.skipIf(pygraphics is None, "the spectrum draws with pygraphics")
class SpectrumMemoryTest(unittest.TestCase):
    """The meter on a 480 x 320 screen fits a board with 2 MB of PSRAM: it
    draws from columns one bar wide, never from a frame of its own."""

    def test_the_view_holds_no_frame(self):
        from spectrum.spectrum_view import SpectrumView

        w, h = 480, 164
        frame = w * h * 2
        blits = []
        tracemalloc.start()
        try:
            view = SpectrumView(w, h)
            view.paint(lambda buf, x, y, bw, bh: blits.append(len(buf)))
            for _ in range(10):
                view.update([0.9] * view.bands, 0.05)
                view.render_columns(lambda buf, x, y, bw, bh: blits.append(len(buf)))
            held, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertTrue(blits)
        self.assertLess(peak, frame // 2, "the view took %d B, against a frame's %d" % (peak, frame))
        self.assertLess(max(blits), frame // 4, "the view drew a frame's worth at once")


class OpenedAtTest(unittest.TestCase):
    """Opened at a song, as Files' Open does: that song's folder, that song first."""

    def test_the_songs_are_that_folder_s_and_it_comes_first(self):
        mp3 = _mp3()
        mp3.places.shown = lambda p: p
        with tempfile.TemporaryDirectory() as d:
            for name in ("b.mp3", "A.MP3", "c.mp3", "notes.txt"):
                open(os.path.join(d, name), "wb").close()
            folder, songs, i = mp3.songs_at(d + "/c.mp3")
            self.assertEqual(folder, d)
            self.assertEqual(songs, [d + "/A.MP3", d + "/b.mp3", d + "/c.mp3"])
            self.assertEqual(i, 2)

    def test_a_song_that_isn_t_there_starts_at_the_first(self):
        mp3 = _mp3()
        mp3.places.shown = lambda p: p
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "a.mp3"), "wb").close()
            self.assertEqual(mp3.songs_at(d + "/gone.mp3")[1:], ([d + "/a.mp3"], 0))


class SpectrumChipTest(unittest.TestCase):

    def test_a_classic_esp32_draws_no_spectrum(self):
        mp3 = _mp3()
        self.assertFalse(mp3.draws_spectrum("Adafruit QT Py ESP32 Pico with ESP32"))
        self.assertFalse(mp3.draws_spectrum("Generic ESP32 module with SPIRAM with ESP32"))

    def test_other_chips_draw_it(self):
        mp3 = _mp3()
        for machine in ("Generic ESP32S3 module with ESP32S3",
                        "Generic ESP32P4 module with ESP32P4",
                        "Raspberry Pi Pico 2 W with RP2350", ""):
            self.assertTrue(mp3.draws_spectrum(machine), machine)


if __name__ == "__main__":
    unittest.main()
