# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""MP3 player: the songs in a folder, with the spectrum of what plays.

The songs are wherever `applibs.app.places` keeps ``music``, all in one list: a
computer's Music folder, or on a board ``/usb/music`` on a USB flash drive,
``/sd/music`` on the SD card, ``/music`` on flash and ``/data/music``. On a
computer ``$MP3_DIR`` names another folder. Opened at a song
(``scope.switch("mp3", at=path)``, as Files' Open does), the list is the
songs in that song's folder, and it plays that one first.

the archived pydevices-examples' mp3_from_sd, with buttons: play and stop, previous and
next, volume. A song that ends runs straight into the next one, with the
output left playing; only a song of another sample rate or channel count
opens the output again. On a board the card is mounted read-only (its writes
are unreliable on this board) and only while the app is open.

It plays to the sound output chosen for the whole device (``audio.out`` in
the connections picker), and choosing another while a song plays moves the
song there: it starts again from the top on the new output. Share, beside
the song's name, casts it to a TV or sends it to a phone, when the device can
(`applibs.app.fileactions`).
"""

import gc
import os
import sys
import time

import lvgl as lv
import multimer

import spectrum
from applibs.app import connections
from applibs.app import data as appdata
from applibs.app import fileactions
from applibs.app import places
from applibs.ui import look as ui

MUSIC = "music"  # the kind of file, for applibs.app.places
VOLUME = 80  # ES8311 steps of 0.5 dB: 80 is -10 dB
MIN_H = 48  # the shortest spectrum worth drawing
MARGIN = 16
GAP = 8
FEED_MS = 20  # how often the next stretch of song is decoded
#: The longest a song's start decodes in one go to give a speaker with its
#: own buffer (Bluetooth) some of the song in hand, and how full of its
#: buffer that is, out of 4.
AHEAD_MS = 1000
AHEAD_QUARTERS = 3

#: The control sizes tried, widest first: button, Play, the volume's
#: percentage and the row's height. The first that fits the width in one
#: row is used; on a narrower screen the volume goes on a row of its own,
#: and the rows are lower to leave the spectrum room on a 320 x 240 screen.
SIZES = ((90, 180, 100, 60), (60, 112, 64, 60))
TWO_ROW_H = 44

state = None  # the open player's state, for the console


def _env(name):
    fn = getattr(os, "getenv", None)
    return fn(name) if fn is not None else None


def music_folder():
    """``$MP3_DIR`` on a computer when it is set, else None."""
    return _env("MP3_DIR") if appdata.desktop() else None


def songs_at(path):
    """The songs in *path*'s folder, in name order, and where *path* is among them.

    Returns:
        ``(folder, songs, i)``: the folder as it's shown, every ``.mp3`` in
        it, and *path*'s index (0 when it isn't one of them).
    """
    folder = path.rsplit("/", 1)[0] if "/" in path else "."
    try:
        names = sorted(os.listdir(folder or "/"))
    except OSError:
        names = []
    songs = [folder + "/" + n for n in names if n.lower().endswith(".mp3")]
    i = songs.index(path) if path in songs else 0
    return places.shown(folder or "/"), songs, i


def draws_spectrum(machine=None):
    """Whether this chip can draw the spectrum while it plays.

    A classic ESP32 can't: drawing the meter takes about a third of the
    interpreter's time there, even paced to rest as long as each frame took,
    and the decoder falls behind into dropouts. The app says so where the
    spectrum would be. An ESP32-S3, a P4 and every other chip draw it.

    Args:
        machine: The firmware's ``sys.implementation._machine``, which ends
            with the chip's name ("... with ESP32"). None reads it.
    """
    if machine is None:
        machine = getattr(sys.implementation, "_machine", "")
    return machine.rsplit(" with ", 1)[-1].strip().upper() != "ESP32"


def layout(width):
    """Where the controls go in an app area *width* pixels wide.

    Args:
        width: the app area's width.

    Returns:
        A dict of ``(x, y, w, h)`` for ``"prev"``, ``"play"``, ``"next"``,
        ``"down"``, ``"volume"`` (the percentage) and ``"up"``, and the rows
        ``"title"`` and ``"top"`` (the spectrum's first) below them.
    """
    m, g = MARGIN, GAP
    y, below = 12, 12
    for b, p, v, h in SIZES:
        # The transport at the left, the volume at the right, a margin's
        # width between them.
        if 2 * m + 4 * b + p + v + 2 * g + m <= width:
            at = {
                "prev": (m, y, b, h),
                "play": (m + b + g, y, p, h),
                "next": (m + b + g + p + g, y, b, h),
                "down": (width - m - 2 * b - v, y, b, h),
                "volume": (width - m - b - v, y, v, h),
                "up": (width - m - b, y, b, h),
            }
            break
    else:
        y, h, below = 6, TWO_ROW_H, 6
        b = (width - 2 * m - 2 * g) // 4
        p = width - 2 * m - 2 * g - 2 * b
        y2 = y + h + 4
        at = {
            "prev": (m, y, b, h),
            "play": (m + b + g, y, p, h),
            "next": (width - m - b, y, b, h),
            "down": (m, y2, b, h),
            "volume": (m + b, y2, width - 2 * m - 2 * b, h),
            "up": (width - m - b, y2, b, h),
        }
        y = y2
    at["title"] = y + h + below
    at["top"] = at["title"] + 2 * below + 16
    return at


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
    returns its index, or None when it can't follow on in this ring.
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
                    nxt = self.following() if self._song_bytes else None
                    if nxt is None:
                        self.stopped = True
                        self._pad()
                        return
                    self.starts.append((self.fed, nxt))
                    self._ended = False
                    self._song_bytes = 0
                    continue
                result, buf = self._get(self.dec)
                if result != 1:  # anything but "more data": the song is over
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


def main(scope):
    try:
        import audiomp3
    except ImportError as e:
        ui.missing(scope, "missing: audiomp3", "The MP3 player needs audiomp3, an MP3 decoder: %s." % (e,))
        return
    try:
        import board_peripherals as bp
    except ImportError:
        bp = None
    if getattr(bp, "audio_out", None) is None:
        ui.missing(scope, "missing: audio out", "The MP3 player needs a board_peripherals module with an audio_out role, which this board's config doesn't have.")
        return
    from audiodev import AudioFormat

    # Without these each song plays on its own, and the output starts again
    # between songs.
    try:
        get_buffer = _byte_reader()
        from audiodev import pump
    except ImportError:
        get_buffer = pump = None
    rings = pump is not None and pump.available() and pump.available("Ring")

    scr = scope.root
    status = ui.status(scope)
    W, H = scope.size
    at = layout(W)
    hdr = getattr(scope, "header", None) or scr
    chosen = music_folder()
    opened = getattr(scope, "at", None)
    first = 0
    if isinstance(opened, str) and opened.lower().endswith(".mp3"):
        places.hold(scope)  # the song may be on the card or a drive
        folder, songs, first = songs_at(opened)
    elif chosen:
        folder = places.shown(chosen)
        try:
            names = sorted(os.listdir(chosen))
        except OSError:
            names = []
        songs = [chosen + "/" + n for n in names if n.lower().endswith(".mp3")]
    else:
        places.hold(scope)  # read-only, while the app is open
        folder = places.where_text(MUSIC)
        songs = places.files(MUSIC, (".mp3",))
    global state
    # "i" is the song heard, "fed" the one being decoded, which runs ahead
    # of it by the ring's depth.
    st = state = {"i": 0, "fed": 0, "out": None, "file": None, "song": None, "meter": None, "metered": None,
                  "nometer": None, "fmt": None, "ring": None, "ring_for": None, "room": 0, "queue": None,
                  "next": None, "vol": VOLUME, "playing": False, "device": None, "short": False, "why": None}

    title = ui.label(scr, "", ui.font, ui.WHITE)
    title.set_pos(MARGIN, at["title"])
    title.set_width(W - 2 * MARGIN)
    title.set_long_mode(lv.label.LONG_MODE.DOTS)

    # What the device can do with the song playing, at the end of its line.
    share = fileactions.button(scr, scope, lambda: songs[st["i"]] if songs else None, font=ui.small)
    share.set_style_pad_ver(2, 0)  # no taller than the line it sits on

    def fit_title():
        share.update_layout()
        room = 0 if share.has_flag(lv.obj.FLAG.HIDDEN) else share.get_width() + GAP
        title.set_width(W - 2 * MARGIN - room)
        share.set_pos(W - MARGIN - share.get_width(), at["title"] - (share.get_height() - ui.font.line_height) // 2)

    fileactions.listen(fit_title)
    share.add_event_cb(lambda e: fileactions.unlisten(fit_title), lv.EVENT.DELETE, None)
    fit_title()

    def halt():
        # Stop what plays and forget what was decoded ahead; the output, the
        # decoder, the ring and the meter stay for the next song.
        # Not playing until play() is done: a step can land anywhere in a
        # change made off the app's timers, and seeing the output stopped
        # it played the next song on the output being given up.
        st["playing"] = False
        st["queue"] = None
        st["next"] = None
        if st["out"] is not None:
            st["out"].stop()
        if st["ring"] is not None:
            st["ring"].clear()

    def close_out():
        # The ring and the meter's tap stay for the next output: made again
        # on each change, they left the heap of a 2 MB-PSRAM board in pieces.
        out = st["out"]
        if out is None:
            return
        out.stop()
        out.detach()
        out.close()
        st["out"] = None
        if st["ring"] is not None:
            st["ring"].clear()

    def close():
        st["playing"] = False
        halt()
        close_out()
        if st["ring"] is not None:
            st["ring"].deinit()
            st["ring"] = None
        spectrum.stop(st["meter"])
        st["meter"] = None
        dec = st["song"]
        if dec is not None and hasattr(dec, "deinit"):
            dec.deinit()
        st["song"] = None
        if st["file"] is not None:
            st["file"].close()
            st["file"] = None

    scope.on_close(close)

    def open_out(fmt_out):
        # A computer names the device chosen in the picker; a board's
        # audio_out plays wherever its own choice routes it.
        kwargs = {} if st["device"] is None else {"device": st["device"]}
        try:
            # A player can trade latency for fewer dropouts: a board
            # with a choice buffers more.
            return bp.audio_out(fmt_out, latency="buffered", **kwargs)
        except TypeError:  # an audio_out that takes no latency
            return bp.audio_out(fmt_out, **kwargs)

    def moved(endpoints):
        # Another output was chosen: what plays starts again there.
        st["device"] = connections.device(endpoints)
        st["why"] = None
        if st["out"] is None:
            return
        playing = st["playing"]
        halt()
        close_out()
        if playing:
            play()

    st["device"] = connections.device(scope.follow("audio.out", moved))

    def load(i):
        """Open song *i* in the decoder, which is made once and kept: its
        buffers are big, and a heap that has been carved up may not find
        room for them again. Returns its format."""
        f = open(songs[i], "rb")
        dec = st["song"]
        if dec is None:
            dec = st["song"] = audiomp3.MP3Decoder(f)
        else:
            dec.file = f
        if st["file"] is not None:
            st["file"].close()
        st["file"] = f
        return dec.sample_rate, dec.channel_count

    def following():
        # The Queue's next song: on in the same ring when its format is the
        # same, else after the ring plays out, on an output opened again.
        i = (st["fed"] + 1) % len(songs)
        try:
            fmt = load(i)
        except OSError:
            return None
        if fmt != st["fmt"]:
            st["next"] = i
            return None
        st["fed"] = i
        return i

    def ring_blocks(out, fmt):
        # As deep as audiodev makes the ring for one file: the pump can run
        # a whole output ring ahead between two of this app's ticks, and a
        # shallower ring would be emptied in between.
        rate, channels = fmt
        frame = channels * 2
        block = 256 * frame
        chunk = max(1, rate * getattr(out, "chunk_ms", 40) // 1000) * frame
        ahead = chunk * 4
        if not pump.on_board() and pump.threaded() and pump.backpressure():
            ahead = max(ahead, pump.ring_bytes(frame, chunk, block))
        return max(6, 2 * ((ahead + block - 1) // block)), block

    def ring_for(out, fmt):
        """The ring for *out* playing songs of *fmt*: the one there is when
        it was made for that format and at least this depth, else a new one.

        The ring is one block of memory (56 KB for a stereo song on I2S),
        and a heap in pieces can lack a hole that big with hundreds of KB
        free. Then a shallower ring is made, down to half the depth, which
        still holds the whole output ring the pump can run ahead, and
        ``st["short"]`` says so. Raises MemoryError when not even that fits:
        the allocator has collected and tried again before it raises."""
        n, block = ring_blocks(out, fmt)
        have = st["ring_for"]
        if st["ring"] is not None and have is not None and have[0] == fmt and have[1] >= n:
            return st["ring"]
        if st["ring"] is not None:
            st["ring"].deinit()
            st["ring"] = None
            st["ring_for"] = None
            gc.collect()  # the old ring's bytes, before the new one asks
        floor = (n + 1) // 2
        depth = n
        while True:
            try:
                ring = pump.Ring(sample_rate=fmt[0], channel_count=fmt[1], frames=256, capacity=depth)
                break
            except MemoryError:
                if depth <= floor:
                    raise MemoryError("no free block of %d KB for the sound buffer" % ((depth * block + 1023) // 1024,))
                depth = max(floor, depth * 3 // 4)
        st["ring"] = ring
        # Kept for any later want up to n: asking again for the full depth
        # on each play would carve the heap up further.
        st["ring_for"] = (fmt, n)
        st["room"] = depth * block
        st["short"] = depth < n
        return ring

    def queued(out):
        """Play the decoder through a ring that songs follow on into, or
        return None when this output won't play a ring through the pump.

        The ring is full before the pump starts on it. Started empty, the
        pump plays silence until the first decodes land, and a Bluetooth
        speaker starts with so little buffered that the first slow decode
        is heard as a gap."""
        if not rings:
            return None
        ring = ring_for(out, st["fmt"])
        q = Queue(get_buffer, st["song"], ring, following, ring_blocks(out, st["fmt"])[1])
        q.feed(st["room"])
        out.play(ring)
        if not getattr(out, "pumped", False):
            out.stop()
            ring.clear()
            # The decoder plays from where the ring took it to: back to the
            # start of the song.
            st["next"] = None
            st["fed"] = st["i"]
            load(st["i"])
            return None
        ahead(q, out)
        return q

    def ahead(q, out):
        # A Bluetooth speaker's stream starts with what its source holds,
        # which at first is the ring's third of a second, and the pump
        # moves the ring there at only about twice the song's speed. A
        # draw or a collection in the next second outlasts that, and the
        # pump sends silence into the stream. So the start decodes on until
        # the source is mostly full, before the rest of the app gets the
        # interpreter back. An output with no buffer of its own (I2S)
        # returns at once.
        sink = getattr(out, "transport", None)
        if not getattr(sink, "c_sink_lead_ms", None) or not hasattr(sink, "stats"):
            return
        want = sink.stats()["capacity"] * AHEAD_QUARTERS // 4
        began = multimer.ticks_ms()
        while not q.stopped and sink.stats()["buffered"] < want:
            if multimer.ticks_diff(multimer.ticks_ms(), began) >= AHEAD_MS:
                return
            fed = q.fed
            q.feed(st["room"])
            if q.fed == fed:
                time.sleep(0.005)  # the ring is full: the pump's turn

    def show(i):
        rate, channels = st["fmt"]
        name = songs[i].rsplit("/", 1)[-1]
        title.set_long_mode(lv.label.LONG_MODE.DOTS)
        title.set_text("%d/%d  %s  (%d Hz, %s)" % (i + 1, len(songs), name[:-4], rate, "stereo" if channels == 2 else "mono"))

    def play(i=None):
        # What stops a song starting is said on screen: raised in a timer's
        # callback, it went to a console nobody was reading, and the player
        # sat there silent.
        try:
            start(i)
        except Exception as e:
            show_exc = getattr(sys, "print_exception", None)  # MicroPython's traceback
            if show_exc is not None:
                show_exc(e)
            why = str(e) or type(e).__name__
            if isinstance(e, MemoryError):
                # Going Home closes the app and gives back all it holds,
                # and opened again it usually finds the room.
                why += ". Open the player again from Home"
            failed(why)

    def failed(why):
        halt()
        st["why"] = "can't play"
        status.set_text(st["why"])
        play_lbl.set_text(lv.SYMBOL.PLAY + "  Play")
        title.set_long_mode(lv.label.LONG_MODE.WRAP)
        title.set_text("Can't play: %s." % (why,))

    def start(i):
        if not songs:
            return
        if i is not None:
            st["i"] = i % len(songs)
        halt()
        st["why"] = None
        fmt = load(st["i"])
        st["fed"] = st["i"]
        if st["out"] is not None and st["fmt"] != fmt:
            close_out()
        if st["out"] is None:
            try:
                st["out"] = open_out(AudioFormat(fmt[0], fmt[1], 16))
            except OSError as exc:  # nowhere to play: no output chosen and no speaker
                stop()
                st["why"] = "can't play: %s" % (exc,)
                status.set_text(st["why"])
                return
            st["why"] = None
            # service() keeps the output fed from this thread, on the app's
            # timer, so it stops when the app closes.
            st["out"].attach(scope)
            st["fmt"] = fmt
        out = st["out"]
        out.set_volume(st["vol"])
        q = st["queue"] = queued(out)
        if q is None:
            out.play(st["song"])
        st["playing"] = True
        show(st["i"])
        play_lbl.set_text(lv.SYMBOL.STOP + "  Stop")
        meter(out)

    def no_spectrum(why):
        # Said where the spectrum would be: nothing else is drawn there.
        st["nometer"] = why
        note = ui.label(scr, "No spectrum: %s." % (why,), ui.font, ui.MUTED)
        note.set_pos(MARGIN, at["top"] + GAP)
        note.set_width(W - 2 * MARGIN)
        note.set_long_mode(lv.label.LONG_MODE.WRAP)

    def meter(out):
        # One meter, and one tap on the pump, for as long as the app is open.
        # Each output of the same format plays through the same pump, so
        # the tap carries on; only another format needs another.
        if st["nometer"] is not None:
            return
        if not getattr(out, "pumped", False):
            status.set_text("no spectrum: not on the audio pump")
            return
        if not draws_spectrum():
            no_spectrum("this chip can't draw it and decode at once")
            return
        try:
            from spectrum.analyzer import levels_for
        except ImportError as e:  # the spectrum draws with pygraphics
            no_spectrum(str(e))
            return
        fmt = out.format
        fmt = (fmt.rate, fmt.channels)
        if fmt == st["metered"]:
            return
        m = st["meter"]
        if m is not None:
            m.set_source(levels_for(out))
            st["metered"] = fmt
            return
        from board_config import display_drv

        if not display_drv.framebuffers():
            no_spectrum("the display has no framebuffer")
            return
        h = scope.rect[3] - at["top"]
        if h < MIN_H:
            no_spectrum("the screen is too short")
            return
        # A smaller meter, low in its space, when the full one won't fit.
        for tall in (h, max(MIN_H, h // 2)):
            try:
                m = spectrum.meter(scope, levels_for(out), at["top"] + h - tall, height=tall)
                break
            except MemoryError:
                m = None
                gc.collect()
        if m is None:
            no_spectrum("not enough memory")
            return
        st["meter"] = m
        st["metered"] = fmt
        spectrum.start(m, scope, (hdr,))

    def stop():
        st["playing"] = False
        halt()
        play_lbl.set_text(lv.SYMBOL.PLAY + "  Play")

    def toggle():
        if st["playing"]:
            stop()
        else:
            play()

    def volume(step):
        st["vol"] = max(0, min(100, st["vol"] + step))
        if st["out"] is not None:
            st["out"].set_volume(st["vol"])
        vol_lbl.set_text("%d%%" % st["vol"])

    def place(obj, name):
        obj.set_pos(at[name][0], at[name][1])

    b, _ = ui.button(scr, lv.SYMBOL.PREV, lambda: play(st["i"] - 1), w=at["prev"][2], h=at["prev"][3], font=ui.big)
    place(b, "prev")
    b, play_lbl = ui.button(scr, lv.SYMBOL.PLAY + "  Play", toggle, w=at["play"][2], h=at["play"][3], font=ui.big)
    place(b, "play")
    b, _ = ui.button(scr, lv.SYMBOL.NEXT, lambda: play(st["i"] + 1), w=at["next"][2], h=at["next"][3], font=ui.big)
    place(b, "next")
    b, _ = ui.button(scr, lv.SYMBOL.VOLUME_MID, lambda: volume(-5), w=at["down"][2], h=at["down"][3], font=ui.big)
    place(b, "down")
    vol_lbl = ui.label(scr, "%d%%" % st["vol"], ui.big, ui.WHITE)
    x, y, w, h = at["volume"]
    vol_lbl.set_width(w)
    vol_lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    vol_lbl.set_pos(x, y + (h - ui.big.line_height) // 2)
    b, _ = ui.button(scr, lv.SYMBOL.VOLUME_MAX, lambda: volume(5), w=at["up"][2], h=at["up"][3], font=ui.big)
    place(b, "up")

    if not songs:
        status.set_text("no songs")
        title.set_text("No songs. Put .mp3 files in %s." % folder)
        return

    def step(t):
        out = st["out"]
        if not st["playing"] or out is None:
            return
        q = st["queue"]
        if q is None:
            # Played straight from the decoder: the output says when the
            # song has run out.
            if not getattr(out, "playing", True) and not out.paused:
                play(st["i"] + 1)
            return
        q.feed(st["room"])
        heard = q.fed - q.ring.level()
        while q.starts and heard >= q.starts[0][0]:
            st["i"] = q.starts.pop(0)[1]
            show(st["i"])
        if q.stopped and not q.ring.level():
            # Played out: a song of another format opens the output again.
            nxt = st["next"]
            if nxt is None:
                stop()
            else:
                play(nxt)

    def tick(t):
        if st["playing"]:
            # A short ring is the first place to look when a song skips.
            status.set_text("playing, low memory" if st["short"] else "playing")
        else:
            status.set_text(st["why"] or "stopped")

    title.set_text("%d song%s in %s" % (len(songs), "" if len(songs) == 1 else "s", folder))
    scope.after(300, lambda t: play(first))
    scope.every(FEED_MS, step)
    scope.every(1000, tick)
