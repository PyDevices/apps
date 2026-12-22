# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play local files through the device output, with a buffered track queue."""

import gc
import time

import multimer
from applibs.app import connections, openwith

FEED_MS = 20
AHEAD_MS = 1000
AHEAD_QUARTERS = 3


def _byte_reader():
    try:
        from audioutility import get_buffer
    except ImportError:
        from audiocore import get_buffer

        # Stock views count samples. Convert once before a short write
        # leaves a byte offset into the block.
        def read(sample):
            result, buf = get_buffer(sample)
            return result, bytes(buf) if buf else buf

        return read
    return get_buffer


class Queue:
    """Songs one after another into one ring that the output plays, so a song
    that ends runs straight into the next and the output never stops.

    The decoder reads its file through the VFS, which only the interpreter's
    thread may do, so `feed` decodes here on the app's timer and the pump
    plays the ring. *following* opens the next song in the decoder and
    returns its index and decoder, or None when it can't follow on in this ring.
    """

    def __init__(self, get_buffer, dec, ring, following, block):
        self._get = get_buffer
        self.dec = dec
        self.ring = ring
        self.following = following
        self.block = block
        #: Bytes written into the ring.
        self.fed = 0
        #: ``(fed, index)`` where each song that followed on starts.
        self.starts = []
        #: True once no more songs follow: the ring plays out what it has.
        self.stopped = False
        self._held = None  # a buffer from the decoder the ring hasn't all taken
        self._at = 0
        self._ended = False
        self._song_bytes = 0
        self._feeding = False

    def feed(self, limit):
        """Top the ring up, with at most *limit* bytes. A timer can land
        inside this, and the decoder's buffer must not be pulled twice."""
        if self._feeding or self.stopped:
            return
        self._feeding = True
        try:
            self._feed(limit)
        finally:
            self._feeding = False

    def _feed(self, limit):
        wrote = 0
        while wrote < limit:
            if self._held is None:
                if self._ended:
                    # A song that yielded nothing would loop here for ever.
                    next_track = self.following() if self._song_bytes else None
                    if next_track is None:
                        self.stopped = True
                        self._pad()
                        return
                    index, self.dec = next_track
                    self.starts.append((self.fed, index))
                    self._ended = False
                    self._song_bytes = 0
                    continue
                result, buf = self._get(self.dec)
                if result == 2:  # the decoder could not read the next block
                    raise OSError("The track could not be decoded")
                if result == 0:
                    self._ended = True
                if not buf:
                    if self._ended:
                        continue
                    return
                self._held = memoryview(buf)
                self._at = 0
            took = self.ring.write(self._held[self._at :])
            self._at += took
            wrote += took
            self.fed += took
            self._song_bytes += took
            if self._at >= len(self._held):
                self._held = None
            if not took:
                return  # the ring is full

    def _pad(self):
        # The output takes whole blocks: the part of one a song ends on
        # would stay in the ring for ever, and the ring would never play
        # out. A ring holding part of a block always has room for the rest.
        short = self.ring.level() % self.block
        if short:
            self.ring.write(bytes(self.block - short))


def _decoder(ending):
    try:
        if ending == ".mp3":
            from audiomp3 import MP3Decoder

            return MP3Decoder
        if ending == ".wav":
            from audiocore import WaveFile

            return WaveFile
        from audiovorbis import VorbisDecoder

        return VorbisDecoder
    except ImportError:
        raise ValueError("%s playback is unavailable on this device" % ending[1:].upper())


def _reset(decoder):
    try:
        from audioutility import reset_buffer
    except ImportError:
        from audiocore import reset_buffer
    reset_buffer(decoder)


class Player:
    """The current track, its playback controls and the remainder of its queue."""

    def __init__(self, scope, songs):
        self.scope = scope
        self.songs = songs
        self.index = 0
        self.decoding = 0
        self.out = self.file = self.decoder = self.format = self.ring = self.queue = None
        self.ending = self.ring_spec = self.next = None
        self.room = 0
        self.volume = 80
        self.playing = self.paused = self.short = False
        self.error = ""
        self.device = connections.device(scope.follow("audio.out", self.move))
        scope.on_close(self.close)
        scope.every(FEED_MS, self.step)

    def close_decoder(self):
        decoder, file = self.decoder, self.file
        self.decoder = self.file = self.ending = None
        try:
            if decoder is not None:
                decoder.deinit()
        finally:
            if file is not None:
                file.close()

    def load(self, index):
        path = self.songs[index]
        ending = openwith.ending(path)
        if ending != ".mp3" or ending != self.ending:
            self.close_decoder()
        file = open(path, "rb")
        try:
            if self.decoder is None:
                self.decoder = _decoder(ending)(file)
            else:
                self.decoder.file = file
        except Exception:
            file.close()
            self.close_decoder()
            raise
        if self.file is not None:
            self.file.close()
        self.file, self.ending = file, ending
        dec = self.decoder
        fmt = dec.sample_rate, dec.channel_count, dec.bits_per_sample
        if fmt[1] not in (1, 2) or fmt[2] != 16:
            raise ValueError("Choose mono or stereo audio with 16-bit PCM samples")
        return fmt

    def following(self):
        index = self.decoding + 1
        if index == len(self.songs):
            return None
        try:
            fmt = self.load(index)
            if fmt == self.format:
                _reset(self.decoder)
        except Exception:
            # Let the already-buffered track finish before reporting the next file's error.
            self.next = index
            return None
        if fmt != self.format:
            self.next = index
            return None
        self.decoding = index
        return index, self.decoder

    def halt(self):
        # A timer can run during output changes on hosts that deliver between bytecodes.
        self.playing = self.paused = False
        self.queue = self.next = None
        if self.out is not None:
            self.out.stop()
        if self.ring is not None:
            self.ring.clear()

    def close_out(self):
        out, self.out = self.out, None
        if out is not None:
            try:
                out.detach()
            finally:
                out.close()

    def close(self):
        try:
            self.halt()
        finally:
            try:
                self.close_out()
            finally:
                try:
                    if self.ring is not None:
                        self.ring.deinit()
                        self.ring = None
                finally:
                    self.close_decoder()

    def move(self, endpoints):
        self.device = connections.device(endpoints)
        if self.out is None:
            return
        playing = self.playing and not self.paused
        self.halt()
        self.close_out()
        if playing:
            self.play(self.index)

    def open_out(self, fmt):
        from audiodev import AudioFormat
        import board_peripherals as bp

        open_audio = getattr(bp, "audio_out", None)
        if open_audio is None:
            raise ValueError("No audio output is available on this device")
        kwargs = {} if self.device is None else {"device": self.device}
        try:
            return open_audio(AudioFormat(*fmt), latency="buffered", **kwargs)
        except TypeError:
            return open_audio(AudioFormat(*fmt), **kwargs)

    def buffered(self):
        try:
            from audiodev import pump

            reader = _byte_reader()
            if not pump.available() or not pump.available("Ring"):
                return None
        except ImportError:
            return None

        rate, channels, _ = self.format
        frame = channels * 2
        block = 256 * frame
        chunk = max(1, rate * getattr(self.out, "chunk_ms", 40) // 1000) * frame
        ahead = chunk * 4
        if not pump.on_board() and pump.threaded() and pump.backpressure():
            ahead = max(ahead, pump.ring_bytes(frame, chunk, block))
        depth = max(6, 2 * ((ahead + block - 1) // block))
        self.ring_for(pump, depth, block)
        _reset(self.decoder)
        q = Queue(reader, self.decoder, self.ring, self.following, block)
        q.feed(self.room)
        self.out.play(self.ring)
        if not getattr(self.out, "pumped", False):
            self.out.stop()
            self.ring.clear()
            self.next = None
            self.decoding = self.index
            self.load(self.index)
            return None
        self.prime_sink(q)
        return q

    def ring_for(self, pump, depth, block):
        if self.ring is not None:
            fmt, have = self.ring_spec
            if fmt == self.format and have >= depth:
                return
            self.ring.deinit()
            self.ring = None
            gc.collect()
        # Leave a usable buffer on a fragmented heap, and keep it across starts.
        floor = (depth + 1) // 2
        size = depth
        while True:
            try:
                self.ring = pump.Ring(sample_rate=self.format[0], channel_count=self.format[1],
                                      frames=256, capacity=size)
                break
            except MemoryError:
                if size <= floor:
                    raise MemoryError("No room for the sound buffer. Reopen Media Player from Home")
                size = max(floor, size * 3 // 4)
        self.ring_spec = self.format, depth
        self.room = size * block
        self.short = size < depth

    def prime_sink(self, q):
        # A Bluetooth sink can underrun while the next UI draw is still going.
        sink = getattr(self.out, "transport", None)
        if not getattr(sink, "c_sink_lead_ms", None) or not hasattr(sink, "stats"):
            return
        want = sink.stats()["capacity"] * AHEAD_QUARTERS // 4
        began = multimer.ticks_ms()
        while not q.stopped and sink.stats()["buffered"] < want:
            if multimer.ticks_diff(multimer.ticks_ms(), began) >= AHEAD_MS:
                return
            fed = q.fed
            q.feed(self.room)
            if q.fed == fed:
                time.sleep(0.005)

    def play(self, index):
        if not 0 <= index < len(self.songs):
            return
        self.index = self.decoding = index
        self.error = ""
        try:
            self.halt()
            fmt = self.load(index)
            if fmt != self.format:
                self.close_out()
            if self.out is None:
                self.out = self.open_out(fmt)
                self.out.attach(self.scope)
                self.format = fmt
            self.out.set_volume(self.volume)
            self.queue = self.buffered()
            if self.queue is None:
                self.out.play(self.decoder)
            self.playing = True
        except Exception as exc:
            self.fail(exc)

    def fail(self, exc):
        self.halt()
        self.close_out()
        self.close_decoder()
        self.error = str(exc) or type(exc).__name__

    def toggle(self):
        if self.paused:
            self.out.resume()
            self.paused = False
        elif self.playing:
            self.out.pause()
            self.paused = True
        else:
            self.play(self.index)

    def change_volume(self, step):
        self.volume = max(0, min(100, self.volume + step))
        if self.out is not None:
            self.out.set_volume(self.volume)

    def step(self, _=None):
        if not self.playing or self.paused:
            return
        try:
            self.advance()
        except Exception as exc:
            self.fail(exc)

    def advance(self):
        q = self.queue
        if q is None:
            if not self.out.playing:
                self.finish(self.index + 1)
            return
        q.feed(self.room)
        heard = q.fed - q.ring.level()
        while q.starts and heard >= q.starts[0][0]:
            self.index = q.starts.pop(0)[1]
        if q.stopped and not q.ring.level():
            self.finish(self.next)

    def finish(self, index):
        transport = getattr(self.out, "transport", None)
        queued = getattr(transport, "queued_size", None)
        drain = getattr(transport, "drain", None)
        if queued is not None and drain is not None and queued() > 0:
            # The ring empties into the output before the speaker has played it.
            # Stop feeding, then let the sink play what's left before closing it.
            self.halt()
            if drain() is False:
                raise OSError("The audio output stopped before the track finished")
        if index is not None and index < len(self.songs):
            self.play(index)
        else:
            self.halt()
            self.close_decoder()
