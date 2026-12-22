# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw the Media Player library, photo viewer and playback controls."""

import sys

import lvgl as lv
from applibs.app import fileactions
from applibs.ui import look as ui

from . import library, pictures

NIGHT = 0x101B23
PANEL = 0x192A34
RAISED = 0x243D47
ART = 0x235652
MINT = 0xA8ECD5
INK = 0xEAF3F2
MUTED = 0xA5BFC3
BANDS = 16
TRACK_PAGE = 18
TRACK_ROW_H = 37
QUEUE_HEADER_H = 26


def _color(rgb):
    return lv.color_hex(rgb)


def _panel(parent, x, y, width, height, color, radius=12):
    obj = ui.plain(lv.obj(parent))
    obj.remove_flag(lv.obj.FLAG.CLICKABLE)
    obj.set_pos(x, y)
    obj.set_size(width, height)
    obj.set_style_bg_color(_color(color), 0)
    obj.set_style_bg_opa(lv.OPA.COVER, 0)
    obj.set_style_radius(radius, 0)
    return obj


def _label(parent, text, x, y, width, font=None, color=INK, wrap=False):
    font = font or ui.small
    label = ui.label(parent, text, font, _color(color))
    label.set_pos(x, y)
    label.set_width(width)
    label.set_long_mode(lv.label.LONG_MODE.WRAP if wrap else lv.label.LONG_MODE.DOTS)
    if not wrap:
        label.set_height(font.line_height + 2)
    return label


def _button(parent, text, action, x, y, width, height=36, active=False):
    bg = MINT if active else RAISED
    btn, label = ui.button(parent, text, action, w=width, h=height, font=ui.small, color=_color(bg))
    btn.set_style_radius(8, 0)
    btn.set_style_bg_color(_color(ART if not active else 0x83CCB5), lv.STATE.PRESSED)
    label.set_style_text_color(_color(NIGHT if active else INK), 0)
    btn.set_pos(x, y)
    return btn, label


def _click(obj, action):
    obj.add_flag(lv.obj.FLAG.CLICKABLE)
    obj.add_event_cb(lambda _: action(), lv.EVENT.CLICKED, None)


class LibraryView:
    def __init__(self, scope, player, photos, formats, music_folder, photo_folder):
        self.scope = scope
        self.player = player
        self.photos = photos
        self.formats = formats
        self.music_folder = music_folder
        self.photo_folder = photo_folder
        self.w, self.h = scope.size
        self.wide = self.w >= 620 and self.h >= 310
        self.margin = max(22, (self.w - 1180) // 2) if self.wide else 10
        self.width = self.w - 2 * self.margin
        self.top = 56 if self.wide else 40
        self.list_top = 60 if self.wide else 43
        self.bar_h = 60 if self.wide else 43
        self.body_h = self.h - self.top - self.bar_h - 10
        self.page = ""
        self.track_page = 0
        self.gallery_page = 0
        self.photo_index = 0
        self.jobs = []
        self.pending = None
        self.loading = False
        self.images = {}
        self.meter = self.meter_out = None
        self.volume_bar = None
        self.bars = []
        self.track_labels = []
        self.track_tiles = []
        self.drawn = None

        scope.root.set_style_bg_color(_color(NIGHT), 0)
        self.base = _panel(scope.root, 0, 0, self.w, self.h, NIGHT, 0)
        m = self.margin
        tabs_x = m
        self.music_tab, _ = _button(self.base, "Music", lambda: self.show("music"), tabs_x, 3, 78)
        self.photo_tab, _ = _button(self.base, "Photos", lambda: self.show("photos"), tabs_x + 86, 3, 80)
        self.body = _panel(self.base, m, self.top, self.width, self.body_h, NIGHT, 0)

        footer = _panel(self.base, m, self.h - self.bar_h - 5, self.width, self.bar_h, PANEL)
        control = 40 if self.wide else 33
        y = (self.bar_h - 34) // 2
        transport_x = self.width - 3 * (control + 4)
        art_side = self.bar_h - 12
        self.mini = _panel(footer, 6, 6, art_side, art_side, ART, 7)
        self._record(self.mini, art_side, art_side)
        self.mini_image = lv.image(self.mini)
        self.mini_paths = None
        _click(self.mini, self.now_playing)
        tx = art_side + 14
        title_h = ui.small.line_height + 2
        note_h = ui.tiny.line_height + 2
        text_y = (self.bar_h - title_h - note_h) // 2
        self.bar_title = _label(footer, "", tx, text_y, transport_x - tx - 5, ui.small)
        self.bar_note = _label(footer, "", tx, text_y + title_h, transport_x - tx - 5, ui.tiny, MUTED)
        for label in (self.bar_title, self.bar_note):
            _click(label, self.now_playing)
        self.prev_button, _ = _button(footer, lv.SYMBOL.PREV, lambda: self.play_offset(-1), transport_x, y, control, 34)
        self.play_button, self.bar_play = _button(footer, lv.SYMBOL.PLAY, self.toggle,
                                                  transport_x + control + 4, y, control, 34, True)
        self.next_button, _ = _button(footer, lv.SYMBOL.NEXT, lambda: self.play_offset(1),
                                      transport_x + 2 * (control + 4), y, control, 34)

    def close(self):
        self.stop_meter()

    def stop_meter(self):
        meter, self.meter = self.meter, None
        self.meter_out = None
        if meter is not None:
            meter.close()

    def current(self):
        p = self.player
        return p.songs[p.index] if p.songs else None

    def play(self, index):
        self.player.play(index)
        self.update()

    def play_offset(self, offset):
        self.play(self.player.index + offset)

    def toggle(self):
        self.player.toggle()
        self.update()

    def now_playing(self):
        self.show("playing")

    def show(self, page):
        if page != "playing":
            self.stop_meter()
        self.page = page
        self.jobs[:] = [job for job in self.jobs if job[0] is self.mini_image]
        if self.pending is not None and self.pending[0] is not self.mini_image:
            self.pending = None
        if self.volume_bar is not None:
            self.volume_bar.delete()
            self.volume_bar = None
        self.body.clean()
        self.body.remove_flag(lv.obj.FLAG.SCROLLABLE)
        # The footer image survives a view change.
        mini = self.images.get(id(self.mini_image))
        self.images.clear()
        if mini is not None:
            self.images[id(self.mini_image)] = mini
        self.bars = []
        self.track_labels = []
        self.track_tiles = []
        self.large_image = None
        self.body.scroll_to_y(0, False)
        if page == "music":
            self.draw_music()
        elif page == "photos":
            self.draw_photos()
        elif page == "photo":
            self.draw_photo()
        else:
            self.draw_playing()
        for button, selected in ((self.music_tab, page == "music"), (self.photo_tab, page in ("photos", "photo"))):
            button.set_style_bg_color(_color(ART if selected else RAISED), 0)
        self.drawn = None
        self.update()

    def _record(self, parent, width, height):
        size = min(width, height) * 3 // 4
        for fraction, color in ((100, NIGHT), (84, RAISED), (75, NIGHT), (61, RAISED), (53, NIGHT), (28, MINT), (7, ART)):
            d = max(2, size * fraction // 100)
            _panel(parent, (width - d) // 2, (height - d) // 2, d, d, color, d // 2)

    def _art(self, parent, x, y, width, height, record=False):
        frame = _panel(parent, x, y, width, height, ART if record else RAISED, 10)
        if record:
            self._record(frame, width, height)
        else:
            icon = ui.label(frame, lv.SYMBOL.IMAGE, ui.big, _color(MUTED))
            icon.center()
        image = lv.image(frame)
        image.add_flag(lv.obj.FLAG.HIDDEN)
        image.remove_flag(lv.obj.FLAG.CLICKABLE)
        return image

    def _schedule(self, image, path, width, height, error=None):
        self.jobs[:] = [job for job in self.jobs if job[0] is not image]
        if self.pending is not None and self.pending[0] is image:
            self.pending = None
        image.add_flag(lv.obj.FLAG.HIDDEN)
        # Keep the old descriptor alive until the widget points elsewhere.
        if path:
            self.jobs.append((image, path, width, height, error))

    def _load_image(self):
        if not self.jobs or self.loading:
            return
        job = self.jobs.pop(0)
        _, path, width, height, _ = job

        def decode():
            return pictures.preview(path, width, height)

        if pictures.Image is not None:
            # Desktop photo decode can take longer than the audio service interval.
            self.loading = True
            self.pending = job

            def done(pixels, error):
                self.loading = False
                if self.pending is job:
                    self.pending = None
                    self._image_done(job, pixels, error)

            self.scope.worker.submit(decode, done)
        else:
            try:
                pixels = decode()
            except (ImportError, OSError, RuntimeError, ValueError, MemoryError) as exc:
                self._image_done(job, None, exc)
            else:
                self._image_done(job, pixels, None)

    def _image_done(self, job, preview, error):
        image, _, width, height, note = job
        if error is not None:
            if note is not None:
                note.set_text("This picture could not be displayed")
            return
        pixels, w, h = preview
        # Hold the previous descriptor until LVGL has switched to the new one.
        keep = {}
        ui.rgb565_image(image, pixels, w, h, keep)
        self.images.update(keep)
        scale = min(256, width * 256 // w, height * 256 // h)
        image.set_scale(scale)
        image.center()
        image.remove_flag(lv.obj.FLAG.HIDDEN)

    def _caption(self, title, detail):
        _label(self.body, title, 0, 1, self.width, ui.big if self.wide else ui.font)
        _label(self.body, detail, 0, 33 if self.wide else 25, self.width, ui.small, MUTED)

    def _empty(self, heading, note):
        self.body.add_flag(lv.obj.FLAG.SCROLLABLE)
        tile = _panel(self.body, 0, self.list_top, self.width, max(68, min(126, self.body_h - self.list_top)), PANEL)
        _label(tile, heading, 12, 9, self.width - 24, ui.font)
        _label(tile, note, 12, 35, self.width - 24, ui.tiny, MUTED, True)

    def _track_rows(self, parent, x, y, width, height, indexes):
        rail = _panel(parent, x, y, width, height, NIGHT, 0)
        rail.add_flag(lv.obj.FLAG.SCROLLABLE)
        rail.set_scroll_dir(lv.DIR.VER)
        rail.set_scrollbar_mode(lv.SCROLLBAR_MODE.ACTIVE)
        for row, index in enumerate(indexes):
            song = self.player.songs[index]
            tile = _panel(rail, 0, row * (TRACK_ROW_H + 4), width - 3, TRACK_ROW_H, PANEL, 8)
            _label(tile, lv.SYMBOL.AUDIO, 9, 10, 22, ui.small, MINT)
            _label(tile, library.title(song), 32, 10, width - 94, ui.small)
            fmt = song.rsplit(".", 1)[-1].upper()
            _label(tile, fmt, width - 52, 11, 46, ui.tiny, MUTED)
            self.track_tiles.append((index, tile))
            _click(tile, lambda i=index: self.play(i))

    def draw_music(self):
        songs = self.player.songs
        self._caption("Music", "%d %s" % (len(songs), "track" if len(songs) == 1 else "tracks"))
        if not songs:
            self._empty("No music in this folder", "Add MP3, WAV or Ogg Vorbis files to %s." % self.music_folder)
            return
        x = 0
        if self.wide:
            side = min(250, self.width // 3)
            tile = _panel(self.body, 0, 60, side, self.body_h - 60, PANEL)
            art_h = min(side - 24, self.body_h - 160)
            self.large_image = self._art(tile, 12, 12, side - 24, art_h, True)
            self.large_size = side - 24, art_h
            self.track_labels.append(_label(tile, "", 12, art_h + 20, side - 24, ui.font))
            _button(tile, "Now Playing", self.now_playing, 12, art_h + 49, side - 24)
            x = side + 14
        start = self.track_page * TRACK_PAGE
        paged = len(songs) > TRACK_PAGE
        self._track_rows(self.body, x, self.list_top, self.width - x, self.body_h - self.list_top,
                         range(start, min(start + TRACK_PAGE, len(songs))))
        if paged:
            self._pager(self.track_page, (len(songs) - 1) // TRACK_PAGE, self.change_track_page)

    def change_track_page(self, page):
        self.track_page = page
        self.show("music")

    def _pager(self, page, last, change):
        y = 5
        left, _ = _button(self.body, lv.SYMBOL.LEFT, lambda: change(page - 1), self.width - 146, y, 42, 32)
        right, _ = _button(self.body, lv.SYMBOL.RIGHT, lambda: change(page + 1), self.width - 42, y, 42, 32)
        self._enabled(left, page > 0)
        self._enabled(right, page < last)
        label = _label(self.body, "%d / %d" % (page + 1, last + 1), self.width - 104, y + 7, 62, ui.small, MUTED)
        label.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)

    def draw_photos(self):
        self._caption("Photos", "%d %s" % (len(self.photos), "photo" if len(self.photos) == 1 else "photos"))
        if not self.photos:
            note = "Add images to %s." % self.photo_folder if self.formats else "This device has no photo decoder."
            self._empty("No photos in this folder", note)
            return
        cols = 3 if self.wide or self.width >= 460 else 2
        rows = 2 if self.body_h >= 270 else 1
        count = cols * rows
        paged = len(self.photos) > count
        card_w = (self.width - (cols - 1) * 10) // cols
        card_h = min(164, (self.body_h - self.list_top - (rows - 1) * 8) // rows)
        start = self.gallery_page * count
        for offset, path in enumerate(self.photos[start:start + count]):
            x, y = (offset % cols) * (card_w + 10), self.list_top + (offset // cols) * (card_h + 8)
            tile = _panel(self.body, x, y, card_w, card_h, PANEL)
            image = self._art(tile, 0, 0, card_w, card_h - 22)
            _label(tile, library.title(path), 8, card_h - 20, card_w - 16, ui.tiny)
            _click(tile, lambda i=start + offset: self.open_photo(i))
            self._schedule(image, path, card_w, card_h - 22)
        if paged:
            self._pager(self.gallery_page, (len(self.photos) - 1) // count, self.change_gallery_page)

    def change_gallery_page(self, page):
        self.gallery_page = page
        self.show("photos")

    def open_photo(self, index):
        self.photo_index = index
        self.show("photo")

    def draw_photo(self):
        i = self.photo_index
        _button(self.body, "Gallery", lambda: self.show("photos"), 0, 0, 86, 34)
        _label(self.body, library.title(self.photos[i]), 95, 8, self.width - 206, ui.font)
        prev, _ = _button(self.body, lv.SYMBOL.LEFT, lambda: self.open_photo(i - 1), self.width - 96, 0, 44, 34)
        nxt, _ = _button(self.body, lv.SYMBOL.RIGHT, lambda: self.open_photo(i + 1), self.width - 44, 0, 44, 34)
        self._enabled(prev, i > 0)
        self._enabled(nxt, i + 1 < len(self.photos))
        image_h = self.body_h - (65 if self.wide else 49)
        image = self._art(self.body, 0, 40, self.width, image_h)
        label = _label(self.body, "", 8, self.body_h - 23, self.width - 16, ui.tiny, MUTED)
        path = self.photos[i]
        if any(path.lower().endswith(ext) for ext in self.formats):
            self._schedule(image, path, self.width, image_h, label)
        else:
            label.set_text("This device cannot display this image format")

    def draw_playing(self):
        w = self.width
        volume_parent = self.body
        if self.wide:
            _label(self.body, "Now Playing", 0, 0, w, ui.big)
            side = min(254, w // 3)
            art_h = min(side, self.body_h - 42)
            x, y = side + 16, 42
            tile_h = min(136, self.body_h - y)
            vx, vy = x, y + tile_h + 6
            qx, qy = x, y + tile_h + 42
            title_y, note_y, bottom_pad = 7, 40, 9
        else:
            vx, vy = w - 112, 0
            y = max(30, ui.font.line_height + 6)
            min_tile_h = 52
            if w >= 286 and self.body_h < y + min_tile_h + QUEUE_HEADER_H + TRACK_ROW_H:
                # Share the tab row with volume so the queue can open on a full track.
                self.volume_bar = _panel(self.base, self.margin + vx, 7, 112, 28, NIGHT, 0)
                volume_parent = self.volume_bar
                vx = y = 0
            else:
                _label(self.body, "Now Playing", 0, 4, vx - 8, ui.font)
            # Leave room for a complete queue row before the list scrolls.
            side = min(142, w * 2 // 5, max(min_tile_h, self.body_h - y - QUEUE_HEADER_H - TRACK_ROW_H))
            art_h = tile_h = side
            x = side + 8
            qx, qy = 0, y + tile_h
            title_y, note_y, bottom_pad = 3, 5 + ui.small.line_height, 3
        self.large_image = self._art(self.body, 0, y, side, art_h, True)
        self.large_size = side, art_h
        detail_w = w - x
        tile = _panel(self.body, x, y, detail_w, tile_h, PANEL)
        self.track_labels.append(_label(tile, "", 10, title_y, detail_w - 20, ui.big if self.wide else ui.small))
        self.meter_note = _label(tile, "", 10, note_y, detail_w - 20, ui.tiny, MUTED)
        self.band_bottom = tile_h - bottom_pad
        self.band_height = max(2, self.band_bottom - note_y - ui.tiny.line_height - 5)
        self.band_step = (detail_w - 20) // BANDS
        for i in range(BANDS):
            bar = _panel(tile, 10 + i * self.band_step, self.band_bottom - 2,
                         max(2, self.band_step - 3), 2, MINT, 2)
            self.bars.append(bar)
        if self.wide:
            share = fileactions.button(self.body, self.scope, self.current, font=ui.small)
            share.set_pos(w - 110, 0)
        _button(volume_parent, "-", lambda: self.volume(-5), vx, vy, 30, 28)
        self.volume_label = _label(volume_parent, "%d%%" % self.player.volume, vx + 36, vy + 6, 46, ui.tiny)
        _button(volume_parent, "+", lambda: self.volume(5), vx + 82, vy, 30, 28)
        self.queue_label = _label(self.body, "Queue", qx, qy, w - qx - 85, ui.font)
        self.queue_page = 0
        self.queue_prev, _ = _button(self.body, lv.SYMBOL.LEFT, lambda: self.page_queue(-1), w - 78, qy, 36, 24)
        self.queue_next, _ = _button(self.body, lv.SYMBOL.RIGHT, lambda: self.page_queue(1), w - 36, qy, 36, 24)
        self.queue = None
        queue_top = qy + QUEUE_HEADER_H
        self.queue_rect = qx, queue_top, w - qx, max(TRACK_ROW_H, self.body_h - queue_top)
        if queue_top + TRACK_ROW_H > self.body_h:
            self.body.add_flag(lv.obj.FLAG.SCROLLABLE)
            self.body.set_scroll_dir(lv.DIR.VER)
            self.body.set_scrollbar_mode(lv.SCROLLBAR_MODE.ACTIVE)

    def volume(self, step):
        self.player.change_volume(step)
        self.volume_label.set_text("%d%%" % self.player.volume)

    def page_queue(self, by):
        last = max(0, (len(self.player.songs) - self.player.index - 1) // TRACK_PAGE)
        self.queue_page = min(last, max(0, self.queue_page + by))
        self._draw_queue(self.player.index)

    def _draw_queue(self, index):
        if self.queue is not None:
            self.queue.delete()
        x, y, w, h = self.queue_rect
        self.queue = _panel(self.body, x, y, w, h, NIGHT, 0)
        self.track_tiles = []
        n = len(self.player.songs) - index
        self.queue_label.set_text("Queue  (%d)" % n if n else "Queue")
        for button in (self.queue_prev, self.queue_next):
            if n > TRACK_PAGE:
                button.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                button.add_flag(lv.obj.FLAG.HIDDEN)
        self._enabled(self.queue_prev, self.queue_page > 0)
        self._enabled(self.queue_next, (self.queue_page + 1) * TRACK_PAGE < n)
        if n:
            start = index + self.queue_page * TRACK_PAGE
            self._track_rows(self.queue, 0, 0, w, h, range(start, min(start + TRACK_PAGE, index + n)))
        else:
            _label(self.queue, "Choose a track in Music to start.", 0, 0, w, ui.small, MUTED)

    @staticmethod
    def _enabled(button, enabled):
        if enabled:
            button.remove_state(lv.STATE.DISABLED)
        else:
            button.add_state(lv.STATE.DISABLED)

    def update(self):
        p = self.player
        path = self.current()
        current = p.index, p.playing, p.paused, p.error, p.short
        if current == self.drawn:
            return
        new_track = self.drawn is None or p.index != self.drawn[0]
        self.drawn = current
        name = library.title(path) if path else "Nothing playing"
        self.bar_title.set_text(name)
        if p.error:
            note = p.error
        elif p.paused:
            note = "Paused  |  Now Playing"
        elif p.playing:
            note = "Playing  |  Low memory" if p.short else "Playing  |  Now Playing"
        else:
            note = "Open Now Playing" if path else "Choose music to play"
        self.bar_note.set_text(note)
        self.bar_play.set_text(lv.SYMBOL.PAUSE if p.playing and not p.paused else lv.SYMBOL.PLAY)
        self._enabled(self.prev_button, p.index > 0)
        self._enabled(self.play_button, bool(path))
        self._enabled(self.next_button, p.index + 1 < len(p.songs))
        for label in self.track_labels:
            label.set_text(name)
        if self.page == "playing" and new_track:
            self.queue_page = 0
            self._draw_queue(p.index)
        for index, tile in self.track_tiles:
            tile.set_style_bg_color(_color(ART if index == p.index else PANEL), 0)
        if new_track:
            art = library.cover(path, self.formats) if path else None
            if self.mini_paths != (path, art):
                self.mini_paths = path, art
                side = self.bar_h - 12
                self._schedule(self.mini_image, art, side, side)
            if self.large_image is not None:
                self._schedule(self.large_image, art, *self.large_size)

    def _meters(self):
        p = self.player
        out = p.out if p.playing else None
        if self.meter_out is not out:
            self.stop_meter()
            self.meter_out = out
            chip = getattr(sys.implementation, "_machine", "").rsplit(" with ", 1)[-1].strip().upper()
            if out is not None and getattr(out, "pumped", False) and chip != "ESP32":
                try:
                    from spectrum.analyzer import levels_for

                    self.meter = levels_for(out)(BANDS)
                except (ImportError, OSError, ValueError, RuntimeError, MemoryError):
                    pass
        levels = self.meter.levels() if self.meter is not None and not p.paused else None
        for i, bar in enumerate(self.bars):
            height = max(2, min(self.band_height, int(self.band_height * levels[i]))) if levels else 2
            bar.set_y(self.band_bottom - height)
            bar.set_height(height)
        note = "Spectrum"
        if p.error:
            note = p.error
        elif p.playing and self.meter is None:
            note = "Spectrum unavailable on this output"
        if self.meter_note.get_text() != note:
            self.meter_note.set_text(note)

    def tick(self, _=None):
        self.update()
        self._load_image()
        if self.page == "playing":
            self._meters()
