# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Spotify's screen: controlkit's now-playing screen, with the speaker's spectrum.

The cover is on the left (in the middle on a square or round screen), and
beside it the device Spotify plays on, the track, the progress line, round
transport buttons and the volume. While the board is the speaker, a
spectrum of twelve tall bars sits under the cover and takes its room from
it; while Spotify plays somewhere else there's no audio here, and the cover
grows back into that space. "Play here" at the end of the device's line
moves playback to the board, on a firmware that has the speaker.
"""

import lvgl as lv
from controlkit import nowplaying
from controlkit.nowplaying import F_SMALL, LINE, SUB, TEAL, show

BANDS = 12
MIN_COVER = 40  # a cover smaller than this leaves no room for the spectrum under it
HERE_W = 96  # "Play here"


class Screen(nowplaying.NowPlaying):
    """The Spotify screen in *root*, *size* pixels, laid out by controlkit's
    `Layout` with the spectrum under the cover rather than in the column.

    *on* maps ``"play"``, ``"next"``, ``"previous"`` and ``"volume"`` (0 to
    100) to what the transport and the slider do, and ``"here"`` to "Play
    here", which shows only with *speaker*. *round_* keeps everything inside
    a round screen's circle.
    """

    def __init__(self, root, size, on, speaker=False, round_=False):
        lay = nowplaying.Layout(size[0], size[1], round_=round_, column_bars=False)
        x, y, s = self.full = lay.cover
        # The spectrum's room comes off the cover: the cover, smaller, with
        # the bars under it as wide as it is, centred where it was.
        bh = max(24, s // 4)
        gap = lay.m // 2 + 4
        c = s - bh - gap
        if c >= MIN_COVER:
            cx = x + (s - c) // 2
            self.small = (cx, y, c)
            bars = (cx, y + s - bh, c, bh)
        else:
            self.small = None
            bars = None
        nowplaying.NowPlaying.__init__(self, root, lay, on, mark="volume", bands=BANDS, bars=bars, volume_max=100)
        self.speaking = False
        self.here = None
        if speaker and lay.source is not None:
            cx, sy, cw = lay.source
            b = self.here = nowplaying.box(root, cx + cw - HERE_W, sy - 5, HERE_W, 28)
            b.set_style_radius(14, 0)
            b.set_style_border_width(1, 0)
            b.set_style_border_color(lv.color_hex(LINE), 0)
            b.add_flag(lv.obj.FLAG.CLICKABLE)
            b.set_ext_click_area(8)
            b.add_event_cb(lambda e: on["here"](), lv.EVENT.CLICKED, None)
            t = nowplaying.label(b, F_SMALL, SUB)
            t.set_text("Play here")
            t.center()
            show(b, False)
            if cw >= nowplaying.COLUMN:
                self.src_name.set_size(cw - HERE_W - 30, F_SMALL.get_line_height())
                self.src_name.set_long_mode(lv.label.LONG_MODE.DOTS)
        show(self.bars.obj, False)
        self.set_accent(TEAL)

    def set_speaker(self, on):
        """With *on* the board is the speaker: the spectrum under a smaller
        cover. Without, the cover takes the whole space."""
        on = bool(on) and self.small is not None
        if on == self.speaking:
            return
        self.speaking = on
        self.move_cover(*(self.small if on else self.full))
        show(self.bars.obj, on)
        if not on:
            self.bars.clear()

    def show_track(self, title, artist, album, meta, playing):
        """A track, and whether it plays: each line only when it has something."""
        self._set_title(title or "Untitled")
        self._lines(artist, album, meta, "")
        self._playback(True)
        show(self.bars.obj, self.speaking)
        self.show_eyebrow("NOW PLAYING" if playing else "PAUSED")
        self.show_playing(playing)

    def show_nothing(self, hint):
        """Nothing playing: *hint* under the title, and the transport to start it."""
        self._set_title("Nothing playing")
        self._lines("", "", "", hint)
        self._playback(False, transport=True)
        self.show_eyebrow("")
        self.show_playing(False)

    def show_device(self, name, here_button):
        """The device Spotify plays on, by *name*, and "Play here" when
        *here_button* is True."""
        self.src_name.set_text(name or "")
        show(self.src_mark, bool(name))
        if self.here is not None:
            show(self.here, here_button)

    def show_note(self, text):
        """A short note between the two times, such as where the sound is."""
        self.codec.set_text(text or "")
