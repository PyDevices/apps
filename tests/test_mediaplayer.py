# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Exercise Media Player playback, spectrum and screen layout."""

import os
import sys
import tempfile
import time
import tracemalloc
import unittest
from array import array
from importlib.util import find_spec
from itertools import combinations, count
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lib"))


from apps.mediaplayer import library, playback
from applibs.app import openwith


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
        dec = _Decoder(songs, order[0])
        ring = _Ring(room)
        left = list(order[1:])

        def following():
            if not left:
                return None
            dec.file = left.pop(0)
            return dec.file, dec

        with mock.patch.dict(sys.modules, {"audioutility": None, "audiocore": _Audiocore}):
            reader = playback._byte_reader()
        return playback.Queue(reader, dec, ring, following, block), ring

    def test_a_song_that_ends_runs_straight_into_the_next(self):
        q, ring = self._queue({"a": [b"aaaa", b"aa"], "b": [b"bbb"]}, ["a", "b"])
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aaaaaabbb")
        self.assertEqual(q.starts, [(6, "b")])
        self.assertTrue(q.stopped)

    def test_following_track_can_use_a_different_decoder(self):
        first = _Decoder({"wav": [b"pcm"]}, "wav")
        vorbis = _Decoder({"ogg": [b"vorbis"]}, "ogg")
        ring = _Ring(64)
        next_track = [(1, vorbis)]
        queue = playback.Queue(_Audiocore.get_buffer, first, ring,
                               lambda: next_track.pop() if next_track else None, 1)
        queue.feed(64)
        self.assertEqual(bytes(ring.data), b"pcmvorbis")
        self.assertEqual(queue.starts, [(3, 1)])
        self.assertTrue(queue.stopped)

    def test_a_full_ring_holds_the_rest_for_the_next_feed(self):
        q, ring = self._queue({"a": [b"aaaa", b"aa"], "b": [b"bbb"]}, ["a", "b"], room=5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"aaaaa")
        ring.play(5)
        q.feed(1000)
        self.assertEqual(bytes(ring.data), b"abbb")

    def test_the_queue_prefers_the_byte_reader(self):
        utility = mock.Mock()
        with mock.patch.dict(sys.modules, {"audioutility": utility, "audiocore": _Audiocore}):
            self.assertIs(playback._byte_reader(), utility.get_buffer)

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
    playing = True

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
    def __init__(self):
        self.repeating = []
        self.followers = {}
        self.closers = []

    def every(self, ms, callback):
        self.repeating.append(callback)

    def follow(self, role, callback):
        self.followers[role] = callback
        return ()

    def on_close(self, callback):
        self.closers.append(callback)


class OutputChangeTest(unittest.TestCase):
    def _play(self, out=_Out, move=True, pump_mod=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        paths = [os.path.join(folder.name, name) for name in ("a.mp3", "b.mp3")]
        for path in paths:
            with open(path, "wb") as f:
                f.write(b"ID3")
        dec = mock.Mock(sample_rate=44100, channel_count=2, bits_per_sample=16)
        pump_mod = pump_mod or _PumpModule()
        pump = mock.Mock(available=lambda *args: True, Ring=pump_mod.Ring, on_board=lambda: True)
        fakes = {
            "audiomp3": mock.Mock(MP3Decoder=lambda f: dec),
            "board_peripherals": mock.Mock(audio_out=out),
            "audiodev": mock.Mock(AudioFormat=lambda *fmt: fmt, pump=pump),
            "audioutility": mock.Mock(get_buffer=lambda d: (1, b"ab")),
        }
        patch = mock.patch.dict(sys.modules, fakes)
        patch.start()
        self.addCleanup(patch.stop)
        scope = _Scope()
        player = playback.Player(scope, paths)
        self.addCleanup(player.close)
        player.play(0)
        if move:
            player.move(())
            player.move(())
        return player, pump_mod, scope

    def test_an_output_change_keeps_the_ring(self):
        player, pump, _ = self._play()
        self.assertEqual(len(pump.rings), 1)
        self.assertTrue(player.playing)

    def test_nowhere_to_play_stops_and_says_so(self):
        outputs = [_Out]

        def audio_out(fmt, **kwargs):
            if not outputs:
                raise OSError("no audio output chosen")
            return outputs.pop()(fmt, **kwargs)

        player, _, scope = self._play(audio_out, move=False)
        scope.followers["audio.out"](())
        self.assertFalse(player.playing)
        self.assertIsNone(player.out)
        self.assertEqual(player.error, "no audio output chosen")

    def test_closing_the_app_releases_file_and_ring(self):
        player, pump, scope = self._play()
        file = player.file
        for close in scope.closers:
            close()
        self.assertTrue(file.closed)
        pump.rings[0].deinit.assert_called_once_with()
        self.assertIsNone(player.ring)

    def test_pause_resumes_the_same_queue(self):
        player, _, _ = self._play(move=False)
        queue = player.queue
        player.toggle()
        self.assertTrue(player.paused)
        with mock.patch.object(queue, "feed") as feed:
            player.step()
            feed.assert_not_called()
        player.toggle()
        self.assertFalse(player.paused)
        self.assertIs(player.queue, queue)

    def test_at_end_the_queue_stops(self):
        player, _, _ = self._play(move=False)
        player.finish(None)
        self.assertFalse(player.playing)
        self.assertIsNone(player.file)

    def test_drains_the_device_before_advancing_to_another_format(self):
        player, _, _ = self._play(move=False)
        transport = mock.Mock(queued_size=lambda: 1024)
        player.out.transport = transport
        with mock.patch.object(player, "play") as play:
            transport.drain.side_effect = lambda: play.assert_not_called()
            player.finish(1)
        transport.drain.assert_called_once_with()
        play.assert_called_once_with(1)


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

        player, pump_mod, _ = self._play(Out, move=False)
        ring = pump_mod.rings[0]
        self.assertEqual(ring.clear.call_count, 1)
        self.assertIsNone(player.queue)
        self.assertEqual(played, [ring, player.decoder])
        self.assertEqual(player.decoding, player.index)
        # Opened again: the ring had taken the decoder past the start.
        self.assertNotIsInstance(player.decoder.file, mock.MagicMock)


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
        # Give each pass 10 ms so a busy host can't exhaust the player's second.
        with mock.patch.object(playback.multimer, "ticks_ms", side_effect=count(step=10)):
            self._play(sink.out(), move=False, pump_mod=sink)
        self.assertGreaterEqual(sink.taken // 4, 36000 * 3 // 4)
        self.assertLess(sink.taken // 4, 36000)

    def test_a_source_that_never_fills_gives_up_in_time(self):
        sink = _DeepSink(full=True)
        began = time.monotonic()
        player, _, _ = self._play(sink.out(), move=False, pump_mod=sink)
        took = time.monotonic() - began
        self.assertGreaterEqual(took, playback.AHEAD_MS / 1000)
        self.assertLess(took, playback.AHEAD_MS / 1000 + 1)

    def test_an_output_without_its_own_buffer_is_fed_once(self):
        _, pump_mod, _ = self._play(move=False)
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

    def test_a_shallower_ring_plays_and_says_so(self):
        heap = _CarvedHeap(40)
        player, _, scope = self._play(move=False, pump_mod=heap)
        full = heap.asked[0]
        self.assertGreater(full, 40)
        self.assertEqual(len(heap.rings), 1)
        self.assertTrue(player.playing)
        self.assertTrue(player.short)
        self.assertGreaterEqual(heap.asked[-1] * 2, full, "shallower than half the depth")
        self.assertEqual(player.room, heap.asked[-1] * 1024)

    def test_no_room_at_all_stops_and_says_why(self):
        heap = _CarvedHeap(1)
        player, _, scope = self._play(move=False, pump_mod=heap)
        self.assertFalse(heap.rings)
        self.assertFalse(player.playing)
        self.assertIsNone(player.queue)
        self.assertIn("No room for the sound buffer", player.error)

    def test_a_shallow_ring_is_kept_for_the_next_song(self):
        heap = _CarvedHeap(40)
        player, _, _ = self._play(move=False, pump_mod=heap)
        asked = len(heap.asked)
        player.play(1)
        self.assertTrue(player.playing)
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

        player, _, scope = self._play(Out, move=False)
        old = made[0]
        before = len(old.played)
        Out.land = scope.repeating[0]  # the feed step, landing in the change
        scope.followers["audio.out"](())
        self.assertEqual(len(old.played), before,
                         "a song played on the output that was given up")
        self.assertEqual(len(made), 2)
        self.assertTrue(made[1].played, "nothing played on the new output")
        self.assertTrue(player.playing)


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



@unittest.skipUnless(find_spec("lvgl"), "needs LVGL")
class LibraryViewTest(unittest.TestCase):
    layouts = (((320, 240), True), ((800, 480), True), ((320, 240), False), ((800, 480), False))

    def _open(self, width, height, home_header=False):
        import _headless
        import lvgl as lv
        from applibs.ui import bar
        from applibs.ui import look
        from apps.mediaplayer import view

        previous = lv.display_get_default() if lv.is_initialized() else None
        _headless.display(width, height)
        self.addCleanup(lv.display_get_default().delete)
        if previous is not None:
            self.addCleanup(previous.set_default)
        top = bar.height_for(width, height) if home_header else 0
        root = look.plain(lv.obj(look.plain(lv.screen_active())))
        root.set_pos(0, top)
        root.set_size(width, height - top)
        root.update_layout()
        scope = SimpleNamespace(root=root, size=(root.get_content_width(), root.get_content_height()))
        player = SimpleNamespace(
            songs=["Track %d.mp3" % n for n in range(view.TRACK_PAGE + 1)],
            index=0, playing=True, paused=False, error=None, short=False,
            volume=100, out=SimpleNamespace(pumped=True),
        )
        screen = view.LibraryView(scope, player, [], (), "Music", "Photos")
        self.addCleanup(screen.close)
        screen.now_playing()
        root.update_layout()
        return screen

    @staticmethod
    def _rect(widget):
        import lvgl as lv

        area = lv.area_t()
        widget.get_coords(area)
        return area.x1, area.y1, area.x2, area.y2

    def _inside(self, parent, widgets):
        box = self._rect(parent)
        left, top, right, bottom = box
        for name, widget in widgets.items():
            x1, y1, x2, y2 = self._rect(widget)
            self.assertTrue(left <= x1 <= x2 <= right and top <= y1 <= y2 <= bottom,
                            "%s %s outside %s" % (name, (x1, y1, x2, y2), box))

    def _disjoint(self, widgets):
        for (name, widget), (other, second) in combinations(widgets.items(), 2):
            x1, y1, x2, y2 = self._rect(widget)
            a1, b1, a2, b2 = self._rect(second)
            self.assertTrue(x2 < a1 or a2 < x1 or y2 < b1 or b2 < y1,
                            "%s %s overlaps %s %s" % (name, (x1, y1, x2, y2), other, (a1, b1, a2, b2)))

    def test_tabs_and_footer_fit_without_overlap(self):
        for size, home_header in self.layouts:
            with self.subTest(size=size, home_header=home_header):
                screen = self._open(*size, home_header=home_header)
                footer = screen.bar_title.get_parent()
                regions = {"Music tab": screen.music_tab, "Photos tab": screen.photo_tab,
                           "body": screen.body, "footer": footer}
                if screen.volume_bar is not None:
                    regions["volume bar"] = screen.volume_bar
                controls = {"cover": screen.mini, "track title": screen.bar_title, "status": screen.bar_note,
                            "previous": screen.prev_button, "play": screen.play_button, "next": screen.next_button}
                self._inside(screen.scope.root, regions)
                self._inside(footer, controls)
                self._disjoint(regions)
                self._disjoint(controls)

    def test_volume_and_queue_fit_without_overlap(self):
        import lvgl as lv

        for size, home_header in self.layouts:
            with self.subTest(size=size, home_header=home_header):
                screen = self._open(*size, home_header=home_header)
                body = screen.body
                volume_parent = screen.volume_label.get_parent()
                volume = {}
                for i in range(volume_parent.get_child_count()):
                    child = volume_parent.get_child(i)
                    if isinstance(child, lv.button):
                        text = child.get_child(0).get_text()
                        if text in ("-", "+"):
                            volume["volume " + text] = child
                self.assertEqual(set(volume), {"volume -", "volume +"})
                volume["volume value"] = screen.volume_label
                self._inside(volume_parent, volume)
                self._disjoint(volume)
                controls = {"queue title": screen.queue_label,
                            "queue previous": screen.queue_prev, "queue next": screen.queue_next,
                            "queue viewport": screen.queue, "cover art": screen.large_image.get_parent(),
                            "track details": screen.meter_note.get_parent()}
                if volume_parent == body:
                    controls.update(volume)
                for name in ("queue previous", "queue next"):
                    self.assertFalse(controls[name].has_flag(lv.obj.FLAG.HIDDEN), name)
                self._inside(body, controls)
                self._disjoint(controls)
                self.assertGreater(len(screen.track_tiles), 1)
                rows = {"track %d" % index: row for index, row in screen.track_tiles}
                self._disjoint(rows)
                first = screen.track_tiles[0][1]
                rail = first.get_parent()
                self.assertEqual(body.get_scroll_y(), 0)
                self._inside(body, {"first queue row before scrolling": first})
                self._inside(screen.queue, {"scrolling track list": rail})
                self._inside(rail, {"first queue row": first})
                for name, row in rows.items():
                    row.scroll_to_view(False)
                    body.update_layout()
                    self._inside(rail, {name + " after scrolling": row})
                    self.assertEqual(body.get_scroll_y(), 0)
                self.assertGreater(rail.get_scroll_y(), 0)
                self._inside(body, controls)
                self._disjoint(controls)

    def test_spectrum_is_suppressed_only_on_classic_esp32(self):
        from apps.mediaplayer import view
        from spectrum import analyzer

        screen = self._open(800, 480)
        for machine, enabled in (
            ("Ai-Thinker ESP32-Audio-Kit with ESP32", False),
            ("Waveshare ESP32-S3-Touch-LCD-4.3 with ESP32-S3", True),
            ("Generic ESP32P4 module with ESP32-P4", True),
            ("Raspberry Pi Pico2 with RP2350", True),
        ):
            with self.subTest(machine=machine):
                spectrum = mock.Mock(levels=lambda: [1] * view.BANDS)
                factory = mock.Mock(return_value=spectrum)
                stub_sys = SimpleNamespace(implementation=SimpleNamespace(_machine=machine))
                screen.stop_meter()
                levels_for = mock.Mock(return_value=factory)
                with mock.patch.object(view, "sys", stub_sys), mock.patch.object(analyzer, "levels_for", levels_for):
                    screen._meters()
                screen.body.update_layout()
                if enabled:
                    levels_for.assert_called_once_with(screen.player.out)
                    factory.assert_called_once_with(view.BANDS)
                    self.assertEqual(screen.meter_note.get_text(), "Spectrum")
                    self.assertTrue(all(bar.get_height() > 2 for bar in screen.bars))
                else:
                    levels_for.assert_not_called()
                    self.assertEqual(screen.meter_note.get_text(), "Spectrum unavailable on this output")
                    self.assertTrue(all(bar.get_height() == 2 for bar in screen.bars))


class LibraryTest(unittest.TestCase):
    def test_only_music_folder_is_used_on_desktop(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("B.wav", "a.MP3", "c.ogg", "notes.txt"):
                open(os.path.join(folder, name), "wb").close()
            os.mkdir(os.path.join(folder, "directory.mp3"))
            with mock.patch.object(library.places, "host", return_value="computer"), \
                 mock.patch.object(library.places, "home_folder", return_value=folder), \
                 mock.patch.object(library.places, "folders", side_effect=AssertionError("legacy folders used")):
                paths, _ = library.collection("music", library.AUDIO)
            self.assertEqual([os.path.basename(path) for path in paths], ["a.MP3", "B.wav", "c.ogg"])

    def test_opened_file_keeps_its_path_and_neighbors(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [folder + "/" + name for name in ("a.wav", "c.ogg")]
            for path in paths:
                open(path, "wb").close()
            found, shown = library.collection("music", library.AUDIO, paths[1])
            self.assertEqual(found, paths)
            self.assertEqual(shown, library.places.shown(folder))
            missing = folder + "/gone.mp3"
            self.assertEqual(library.collection("music", library.AUDIO, missing)[0], [missing] + paths)

    def test_files_routes_audio_to_media_player_and_keeps_photos(self):
        import json

        info = {}
        for name in ("mediaplayer", "photos"):
            with open(os.path.join(ROOT, "apps", name, "app.json")) as f:
                info[name] = json.load(f)
        for ext in library.AUDIO:
            self.assertEqual(openwith.handlers("sample" + ext.upper(), info), [("mediaplayer", "Media Player")])
        self.assertEqual(openwith.handlers("photo.jpg", info),
                         [("mediaplayer", "Media Player"), ("photos", "Photos")])
        self.assertEqual(openwith.handlers("photo.webp", info), [("mediaplayer", "Media Player")])
