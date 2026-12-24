# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The receiver's screen: the cover, what's playing, the transport, and calls.

`Screen` is applibs.ui.controls's now-playing screen with the receiver's own parts
added: the pairing steps, the sender's battery and signal, shuffle and
repeat, and a call's card. It builds every widget once and then only
changes them: a new track sets labels, and a new cover sets one image.
A call shows a card over the player until it
ends. Nothing here talks to Bluetooth; the app hands it what the sink and
the hands-free unit say.
"""

import lvgl as lv
from applibs.ui.controls import RingButton, glyphs
from applibs.media import nowplaying
from applibs.media.nowplaying import BG, COLUMN, F_BIG, F_BODY, F_HUGE, F_MID, F_SMALL, F_TINY, F_TITLE, LINE, MODE_HIT, MODE_ICON, MUTED, SUB, SWITCH_ROOM, TEAL, TEXT, clock
from applibs.media.nowplaying import box as _box
from applibs.media.nowplaying import label as _label
from applibs.media.nowplaying import show as _show
from applibs.ui.controls.theme import BLACK
from applibs.ui import look as ui
from applibs.ui import symbols

AMBER = 0xFFB74D  # a warning about the sender: its battery, its signal
GREEN = 0x66BB6A  # answer
RED = 0xEF5350  # decline and hang up

WEAK_DB = -10  # a link this far below the radio's ideal range is weak
# The phone's battery as its hands-free link reports it, 0 to 5, and the icon
# for each. At LOW_BATTERY or under it turns amber. A sender with no
# hands-free link, such as a computer, reports none.
BATTERY = ("battery_0_bar", "battery_1_bar", "battery_2_bar", "battery_4_bar", "battery_5_bar", "battery_full")
LOW_BATTERY = 1
# The sender's battery as AVRCP reports it, a state rather than a level, and
# the icon and colour for each: what shows without the hands-free link's. A
# sender that reports neither shows none.
PLAYER_BATTERY = {"full": ("battery_full", MUTED), "normal": ("battery_5_bar", MUTED),
                  "warning": ("battery_2_bar", AMBER), "critical": ("battery_0_bar", AMBER),
                  "external": ("battery_charging_full", MUTED)}
SIGNAL_BARS = 4  # the phone's signal, 0 to 5, as this many bars
# What the card says over the caller for each of HandsFree's call states.
# The calls setting's label, beside its switch in the header.
CALLS_LABEL = "Phone calls and battery"
# On a board, where the speaker runs for every app, Settings has them: the
# switch's place holds a button that opens it.
LINK_LABEL = "Calls and texts"
SETTINGS_TEXT = "Settings"
STATUS_W = 120  # the shell's status line, moved to the label's left
HEADER_ROOM = 480  # the least header width the switch, its label and the status line share with the title
# The pairing steps as one paragraph, where there's no room for them numbered.
STEPS_TEXT = "Open Bluetooth on your phone and choose this name. Then select your audio output on the phone."
CALL_WORDS = {"incoming": "INCOMING CALL", "dialing": "CALLING", "alerting": "RINGING", "active": "ON A CALL",
              "held": "ON HOLD"}


# The call card's small ring, main ring and gap on each size of screen.
CALL_RINGS = {"large": (64, 80, 40), "medium": (48, 60, 24), "small": (36, 44, 20)}


class Layout(nowplaying.Layout):
    """Where everything goes in an app area *w* x *h* pixels: applibs.ui.controls's
    now-playing layout, with the pairing steps and the call card.

    *switch* is True when the calls setting sits in the app's area, not in
    the shell's header: room is kept for it at the top. *round_* keeps
    everything inside a round screen's circle.
    """

    def __init__(self, w, h, switch=False, round_=False):
        nowplaying.Layout.__init__(self, w, h, switch, round_)
        size = self.size
        self.compact_call = not round_ and w <= 320 and (w < 320 or h <= 240)
        # Below 240 pixels the call note can wrap and three captions may
        # run off the edges. Keep the rings and their 20-pixel tap clearance.
        self.narrow_call = self.compact_call and w < 240
        self.call_rings = (36, 44, 30) if self.compact_call and not self.narrow_call else CALL_RINGS[size]
        if size == "large":
            self.caller_font = F_HUGE
            self.step_font, self.step_pitch, self.step_ring = F_BODY, 52, 32
        elif size == "medium":
            self.caller_font = F_TITLE
            self.step_font, self.step_pitch, self.step_ring = F_SMALL, 36, 26
        else:
            self.caller_font = F_MID
            self.step_font, self.step_pitch, self.step_ring = F_TINY, 30, 22
        tx, ty, tw = self.text[:3]
        if self.kind == "wide":
            self.steps = (tx, tw, 150)
            self._call_side(tx, tw, ty)
        elif self.kind == "side":
            # A small screen has no room for the numbered steps: they're a
            # paragraph under the name, and the stream's details are left out.
            top = ty + 4
            self.steps = (tx, tw, top + 50) if size == "medium" else None
            self._call_side(tx, tw, top)
        else:
            self._call_stack()
        self.pair_ring = self.cover[2] * 300 // 368

    def _call_side(self, cx, cw, ty):
        """The call card beside the cover: its lines, then its buttons along
        the bottom, under the lines when they fit there."""
        small, big, gap = self.call_rings
        by = self.h - big - 36 if self.kind == "wide" else self.h - self.m - (26 if self.size == "medium" else 20) - big
        x = cx if cw >= 2 * small + big + 2 * gap else self.m
        self.call_text = (cx, ty, cw, by - 8 - ty)
        self.call_buttons = (x, by, x, by)

    def _call_stack(self):
        w, bottom = self.w, self.bottom
        self.steps = None  # the steps go in a paragraph under the name
        self.paragraph = self._band(self.text[1] + 40, bottom - 30)
        small, big, gap = self.call_rings
        by = bottom - 20 - big
        # Its captions' row has to fit inside a round screen too.
        while self.round and self._band(by + big, by + big + 20)[1] < 2 * small + big + 4 * gap and by > self.text[1] + 60:
            by -= 4
        # Keep both captions while ringing. On a narrow screen the three
        # active buttons use their caption row so the call note can wrap.
        ay = by + 20 if self.narrow_call else by
        ty = self.text[1]
        x, bw = self._band(ty, ay - 4)
        self.call_text = (x, ty, bw, ay - 4 - ty)
        self.call_buttons = ((w - 2 * big - 2 * gap) // 2, by, (w - 2 * small - big - 2 * gap) // 2, ay)


class Screen(nowplaying.NowPlaying):
    """Everything on the receiver's screen, in *root* (*size* pixels), laid
    out for that size by `Layout`. *switch* and *round_* are `Layout`'s.

    *on* maps ``"play"``, ``"next"``, ``"previous"``, ``"seek"``, ``"repeat"``,
    ``"shuffle"`` and ``"volume"`` to what the buttons and the slider do, and
    ``"answer"``, ``"hangup"``, ``"mute"`` and ``"route"`` to the call card's
    buttons, and ``"phone"`` to the button that opens the keypad and texts.
    """

    def __init__(self, root, size, on, switch=False, round_=False):
        lay = Layout(size[0], size[1], switch, round_)
        nowplaying.NowPlaying.__init__(self, root, lay, on, mark="bluetooth", bands=0)
        self.volume_buttons = ()
        if "louder" in on:
            x, width, y = lay.volume[:3]
            button_w = (width - 36) // 2
            down, _ = ui.button(root, "-", on["quieter"], w=button_w, h=30)
            up, _ = ui.button(root, "+", on["louder"], w=button_w, h=30)
            down.set_pos(x + 27, y - 15)
            up.set_pos(x + 31 + button_w, y - 15)
            self.volume_buttons = (down, up)
        self._link_notes = []
        self._phone_notes = []
        self._phone_battery = None
        self._player_battery = None
        self.call_state = None
        self._build_pairing(*lay.cover)
        self._build_status()
        self._build_modes()
        self._build_call(size)
        # The sender's line stays over the call card: the battery always shows.
        for o in (self.src_mark, self.src_name, self.signal, self.battery, self.warn):
            o.move_foreground()
        self.set_accent(TEAL)

    # -- building -------------------------------------------------------

    def _build_pairing(self, x, y, s):
        # Pairing: the Bluetooth mark in rings, where the cover goes.
        pair = self.pair = _box(self.root, x, y, s, s)
        ring = self.lay.pair_ring
        self.rings = []
        for d, opa in ((ring, 50), (ring * 7 // 10, 90), (ring * 2 // 5, 255)):
            c = _box(pair, (s - d) // 2, (s - d) // 2, d, d)
            c.set_style_radius(lv.RADIUS_CIRCLE, 0)
            c.set_style_border_width(1, 0)
            c.set_style_border_opa(opa, 0)
            self.rings.append(c)
        self.pair_mark = glyphs.tinted(pair, "bluetooth", max(8, ring // 4), lv.color_hex(TEAL))
        self.pair_mark.center()
        _show(pair, False)
        # Beside it, the steps, and the PIN an older device asks for.
        lay = self.lay
        sx, sw, _ = lay.steps or (0, COLUMN, 0)
        pitch, d, font = lay.step_pitch, lay.step_ring, lay.step_font
        steps = self.steps = _box(self.root, sx, 150, sw, 4 * pitch + 10)
        self.step_rings = []
        for i, text in enumerate(("Open Bluetooth on your phone", "Choose this name in its list", "Choose your audio output on the phone")):
            ring = _box(steps, 0, i * pitch, d, d)
            ring.set_style_radius(lv.RADIUS_CIRCLE, 0)
            ring.set_style_border_width(1, 0)
            num = _label(ring, F_SMALL if d > 24 else F_TINY, TEXT)
            num.set_text(str(i + 1))
            num.center()
            lbl = _label(steps, font, SUB)
            lbl.set_width(sw - d * 3 // 2)
            lbl.set_text(text)
            lbl.set_pos(d * 3 // 2, i * pitch + (d - font.get_line_height()) // 2)
            self.step_rings.append(ring)
        self.pin = _label(steps, F_SMALL if d > 24 else F_TINY, MUTED, 1)
        self.pin.set_width(sw)
        self.pin.set_pos(0, 3 * pitch + 12)
        _show(steps, False)
        # The pairing steps as a paragraph, where they don't fit numbered.
        # Lower down a round screen is wider: it takes the width it has there.
        tx, ty, tw = lay.text[:3]
        px, pw = lay.paragraph if lay.center else (tx, tw)
        self.para = _label(self.root, F_BODY if lay.size == "medium" else F_SMALL, SUB)
        self.para.set_pos(px, ty)
        self.para.set_width(pw)
        if lay.center:
            self.para.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        _show(self.para, False)

    def _build_status(self):
        # The sender's battery at the right end of its line, on its side like
        # a phone's, its signal beside it, and a warning about the link.
        root = self.src_root
        cx, sy, cw = self.lay.source or (0, 0, COLUMN)
        wx = self.src_room
        self.battery = symbols.image(root, "battery_full", 24, lv.color_hex(MUTED))
        self.battery.set_rotation(900)
        self.battery.set_pos(cx + cw - 22, sy - 3)
        self.battery_state = None
        _show(self.battery, False)
        # The phone's signal beside it: thin bars, filled up to the level.
        sig = self.signal = _box(root, cx + cw - 56, sy + 3, 4 * SIGNAL_BARS + 3 * (SIGNAL_BARS - 1), 14)
        self.signal_bars = []
        for i in range(SIGNAL_BARS):
            h = 5 + i * 3
            bar = _box(sig, i * 7, 14 - h, 4, h)
            bar.set_style_radius(1, 0)
            bar.set_style_border_width(1, 0)
            bar.set_style_border_color(lv.color_hex(MUTED), 0)
            bar.set_style_bg_color(lv.color_hex(MUTED), 0)
            self.signal_bars.append(bar)
        self.signal_state = None
        _show(sig, False)
        # The phone's keypad and texts, left of its signal: shown while the
        # phone's calls or texts are linked. With no room for the source's
        # line, it sits at the top left, above what's playing.
        if self.lay.source is None:
            pad = self.pad_btn = _box(self.root, *self._pad_corner(28))
        elif cw < COLUMN:  # a short line: the button smaller, the name shorter
            pad = self.pad_btn = _box(root, cx + cw - 86, sy - 5, 28, 28)
            self.src_name.set_width(min(self.src_room - 24, cw - 108))
        else:
            pad = self.pad_btn = _box(root, cx + cw - 96, sy - 10, 36, 36)
        pad.add_flag(lv.obj.FLAG.CLICKABLE)
        pad.set_ext_click_area(6)
        self.pad_icon = glyphs.tinted(pad, "dialpad", 20, lv.color_hex(MUTED))
        self.pad_icon.center()
        pad.add_event_cb(lambda e: self.on["phone"](), lv.EVENT.CLICKED, None)
        _show(pad, False)
        self.warn = _label(root, F_SMALL, AMBER)
        self.warn.set_size(cw - wx - 104, F_SMALL.get_line_height())
        self.warn.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.warn.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
        self.warn.set_pos(cx + wx, sy + 1)

    def _pad_corner(self, s):
        """``(x, y, s, s)``: the keypad's button at the top left, just above
        what's playing, inside the circle on a round screen."""
        lay = self.lay
        y = max(0, lay.text[1] - s - 1)
        if not lay.round:
            return lay.m, y, s, s
        r = lay.w / 2
        x = int(r - (r * r - (r - y) ** 2) ** 0.5) + 2
        return x, y, s, s

    def _build_modes(self):
        # Repeat and shuffle, lit in the accent while on; "single" marks the
        # repeat with a small 1, as the icons package has no repeat-one icon.
        # Over the volume they line up with its mark and the slider's end; on
        # a row with it, they sit at its ends.
        sx, rx = self.lay.modes
        y = self.lay.volume[3]
        self._modes = (None, None)
        self._modes_on = False
        self.shuffle, self.shuffle_icon = self._mode_button(sx, y, "shuffle")
        self.repeat, self.repeat_icon = self._mode_button(rx, y, "repeat")
        one = self.repeat_one = _label(self.repeat, F_TINY, TEXT)
        one.set_text("1")
        one.align_to(self.repeat_icon, lv.ALIGN.TOP_RIGHT, 6, -8)
        _show(one, False)

    def _mode_button(self, x, y, name):
        """A button for mode *name* with the icon of that name: ``(button, icon)``."""
        b = _box(self.root, x, y - MODE_HIT // 2, MODE_HIT, MODE_HIT)
        b.add_flag(lv.obj.FLAG.CLICKABLE)
        b.add_event_cb(lambda e: self.on[name](), lv.EVENT.CLICKED, None)
        img = symbols.image(b, name, MODE_ICON, lv.color_hex(MUTED))
        img.center()
        img.remove_flag(lv.obj.FLAG.CLICKABLE)
        _show(b, False)
        return b, img

    # -- what the app calls ---------------------------------------------

    def set_accent(self, rgb):
        """Take *rgb* as the screen's colour: from the cover, or the default."""
        nowplaying.NowPlaying.set_accent(self, rgb)
        c = lv.color_hex(rgb)
        for ring in self.rings:
            ring.set_style_border_color(c, 0)
        for ring in self.step_rings:
            ring.set_style_border_color(c, 0)
        glyphs.tint(self.pair_mark, c)
        self._paint_modes()

    def show_pairing(self, name, pin=None):
        """Nothing connected: the name to pick on the phone, and the steps."""
        self._pairing(True)
        self._cover_shown(False)
        self.set_accent(TEAL)
        self._set_title(name)
        self.eyebrow.set_text("READY TO PAIR")
        _show(self.eyebrow, self.lay.eyebrow)
        self._lines("", "", "", "")
        # The steps start under the name, however many lines it takes.
        self.text.update_layout()
        lay = self.lay
        pin_text = "PIN FOR OLDER DEVICES  %s" % pin if pin else ""
        self.pin.set_text(pin_text)
        if lay.steps is None:
            # No room for the numbered steps: they're a paragraph under the name.
            para = self.para
            para.set_text(STEPS_TEXT + ("\n" + pin_text if pin else ""))
            para.set_y(lay.text[1] + self.title.get_y() + self.title.get_height() + 8)
            _show(para, True)
        else:
            self.steps.set_y(max(lay.steps[2], lay.text[1] + self.title.get_y() + self.title.get_height() + 22))
        self.show_source("", None)
        self._playback(False)

    def show_idle(self, peer, hint="Play something on your phone, or tap play."):
        """Connected, nothing playing yet; *hint* says what to do."""
        self._pairing(False)
        self._set_title(peer or "Connected")
        self.eyebrow.set_text("CONNECTED")
        _show(self.eyebrow, True)
        self._lines("", "", "", hint)
        self._playback(False, transport=True)

    def show_track(self, title, artist, album, number, count, genre):
        """A track: every line the sender filled in, and nothing for the rest."""
        self._pairing(False)
        self._set_title(title or "Untitled")
        meta = []
        # The number and the count can come from different places: Android
        # takes the number from the file's tag and the count from the
        # player's queue, so one file played alone reads "2 of 1".
        if number:
            meta.append("TRACK %d OF %d" % (number, count) if count and count >= number else "TRACK %d" % number)
        if genre:
            meta.append(genre.upper())
        self._lines(artist, album, "  /  ".join(meta), "")
        self._playback(True)

    def show_status(self, status):
        """The play status: the eyebrow over the title, and play or pause."""
        word = {"playing": "NOW PLAYING", "paused": "PAUSED", "stopped": "STOPPED", "error": "PLAYER ERROR",
                "seeking forward": "FAST FORWARD", "seeking back": "REWIND"}.get(status, "")
        self.show_eyebrow(word)
        self.show_playing(status == "playing")

    def show_source(self, name, link):
        """The sender's name and what its link says: the codec, rate and
        channels under the progress bar once the rate is known, its battery
        whenever it reports one, and a weak signal."""
        self.src_name.set_text(name)
        _show(self.src_mark, bool(name))
        parts = []
        notes = []
        if link:
            if link.get("codec"):
                parts.append(link["codec"])
            rate = link.get("sample_rate")
            if rate:
                parts.append("%g kHz" % (rate / 1000))
                mode = link.get("channel_mode")
                if mode:
                    parts.append(mode[0].upper() + mode[1:])
            else:
                parts = []  # no stream yet: no codec to speak of
            rssi = link.get("rssi_delta")
            if rssi is not None and rssi <= WEAK_DB:
                notes.append("Weak signal")
        self.codec.set_text("  /  ".join(parts))
        self._link_notes = notes
        self._notes()
        self._player_battery = link.get("battery") if link else None
        self._show_battery()

    def show_phone(self, battery, signal, service):
        """The phone's battery and signal from its hands-free link, each 0 to
        5 or None for none, and whether it has network service (None when it
        hasn't said). Its battery shows in place of the player's."""
        self._phone_battery = battery
        self._show_battery()
        state = (signal, service)
        if state != self.signal_state:
            self.signal_state = state
            _show(self.signal, signal is not None)
            if signal is not None:
                lit = 0 if service is False else (max(0, min(5, signal)) * SIGNAL_BARS + 2) // 5
                for i, bar in enumerate(self.signal_bars):
                    bar.set_style_bg_opa(lv.OPA.COVER if i < lit else lv.OPA.TRANSP, 0)
            self._phone_notes = ["No service"] if service is False else []
            self._notes()

    def show_pad(self, on):
        """Show the button that opens the phone's keypad and texts."""
        _show(self.pad_btn, on)

    def _notes(self):
        self.warn.set_text("  /  ".join(self._phone_notes + self._link_notes))

    def _show_battery(self):
        # The hands-free link's level, 0 to 5, else the player's state.
        state = self._phone_battery if self._phone_battery is not None else self._player_battery
        if state == self.battery_state:
            return
        self.battery_state = state
        if state is None or (isinstance(state, str) and state not in PLAYER_BATTERY):
            _show(self.battery, False)
            return
        if isinstance(state, str):
            icon, colour = PLAYER_BATTERY[state]
        else:
            level = max(0, min(5, state))
            icon, colour = BATTERY[level], AMBER if level <= LOW_BATTERY else MUTED
        self.battery.set_src(symbols.dsc(icon, 24))
        symbols.tint(self.battery, lv.color_hex(colour))
        _show(self.battery, True)

    def show_modes(self, repeat, shuffle):
        """The sender's *repeat* ("off", "single", "all" or "group") and
        *shuffle* ("off", "all" or "group"). A button for a mode the sender
        doesn't report (None) is hidden; with neither, the volume moves back
        beside the play button."""
        modes = (repeat, shuffle)
        if modes == self._modes:
            return
        self._modes = modes
        self._place_modes()
        self._paint_modes()

    def show_call(self, state, caller, phone, here, muted, mic, takes=True):
        """The call card for HandsFree's call *state*, or none for ``None``
        and ``"idle"``.

        *caller* is the other side's name, or number, *phone* the phone's name, *here*
        whether the call's audio is on the board, *muted* whether the
        microphone is off, and *mic* whether the board has one to send.
        *takes* is False on a board that can't take a call's audio at all:
        the card then answers and hangs up only, and the call stays on the
        phone.
        """
        on = state in CALL_WORDS
        self.call_state = state if on else None
        _show(self.card, on)
        if not on:
            return
        ringing = state == "incoming"
        self.call_word.set_text(CALL_WORDS[state])
        self.caller.set_text(caller or "Unknown number")
        self.call_phone.set_text("on %s" % phone if phone else "")
        _show(self.call_phone, bool(phone))
        compact = self.lay.compact_call
        if not takes:
            note = "Audio stays on the phone" if compact else "The call's audio stays on the phone"
        elif ringing:
            note = "Answer to use this speaker" if compact else "Answer here to talk through this speaker"
        elif not here:
            note = "Talking on the phone"
        elif not mic:
            note = ("No mic. Caller can't hear you" if compact
                    else "This board can't send its microphones: the caller can't hear you")
        elif muted:
            note = "Microphones off"
        else:
            note = "Using speaker and mics" if compact else "Talking through this speaker and its microphones"
        self.call_note.set_text(note)
        _show(self.call_time, state == "active")
        colour = GREEN if ringing else self.accent
        for ring in self.call_rings:
            ring.set_style_border_color(lv.color_hex(colour), 0)
        glyphs.tint(self.call_mark, lv.color_hex(colour))
        self.call_word.set_style_text_color(lv.color_hex(colour), 0)
        for b in (self.answer, self.decline):
            _show(b.obj, ringing)
        for b in (self.mute, self.route):
            _show(b.obj, not ringing and takes)
        _show(self.hang.obj, not ringing)
        for lbl in self.ring_labels:
            _show(lbl, ringing)
        for i, lbl in enumerate(self.call_labels):
            _show(lbl, not self.lay.narrow_call and not ringing and (takes or i == 2))
        self.mute.set_icon(glyphs.image("mic_off" if muted else "mic", self._icon_small))
        self.mute.set_enabled(here and mic)
        self.call_labels[0].set_text("Unmute" if muted else "Mute")
        self.route.set_icon(glyphs.image("phone" if here else "volume", self._icon_small))
        if self.lay.compact_call:
            self.call_labels[1].set_text("Phone" if here else "Speaker")
        else:
            self.call_labels[1].set_text("Use phone" if here else "Use speaker")

    def show_call_time(self, ms):
        """How long the call has been answered."""
        self.call_time.set_text(clock(ms))

    # -- inside ---------------------------------------------------------

    def _place_modes(self):
        repeat, shuffle = self._modes
        on = self._modes_on
        _show(self.repeat, on and repeat is not None)
        _show(self.shuffle, on and shuffle is not None)
        _, _, alone, _, under = self.lay.volume
        y = under if repeat is not None or shuffle is not None else alone
        self.vol_mark.set_y(y - 9)
        self.vol.set_y(y)

    def _paint_modes(self):
        repeat, shuffle = self._modes
        for icon, mode in ((self.repeat_icon, repeat), (self.shuffle_icon, shuffle)):
            lit = mode not in (None, "off")
            symbols.tint(icon, lv.color_hex(self.accent if lit else MUTED))
        _show(self.repeat_one, repeat == "single")
        self.repeat_one.set_style_text_color(lv.color_hex(self.accent), 0)

    def _build_call(self, size):
        """The call card: over everything but the sender's line, hidden
        until a call."""
        on = self.on
        card = self.card = _box(self.root, 0, 0, size[0], size[1])
        card.add_flag(lv.obj.FLAG.CLICKABLE)  # nothing under it takes a touch
        card.set_style_bg_opa(lv.OPA.COVER, 0)
        card.set_style_bg_color(lv.color_hex(BG), 0)
        lay = self.lay
        x, y, s = lay.cover
        rings = _box(card, x, y, s, s)
        self.call_rings = []
        ring = lay.pair_ring
        for d, opa in ((ring, 50), (ring * 7 // 10, 90), (ring * 2 // 5, 255)):
            c = _box(rings, (s - d) // 2, (s - d) // 2, d, d)
            c.set_style_radius(lv.RADIUS_CIRCLE, 0)
            c.set_style_border_width(1, 0)
            c.set_style_border_opa(opa, 0)
            self.call_rings.append(c)
        self.call_mark = glyphs.tinted(rings, "handset", max(8, ring // 4), lv.color_hex(GREEN))
        self.call_mark.center()
        _show(rings, s > 0)
        cx, cy, cw, ch = lay.call_text
        col = _box(card, cx, cy, cw, ch)
        col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        beside = lay.compact_call and lay.kind == "side"
        col.set_style_pad_row(2 if lay.compact_call else 8 if lay.size == "large" else 4, 0)
        if lay.center:
            col.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        small_font = lay.size == "small"
        self.call_word = _label(col, F_SMALL, GREEN, 2)
        self.caller = _label(col, lay.caller_font, TEXT)
        self.caller.set_size(cw, lay.caller_font.get_line_height())
        self.caller.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.call_phone = _label(col, F_SMALL if small_font else F_BODY, SUB)
        if lay.narrow_call:
            self.call_phone.set_size(cw, F_SMALL.get_line_height())
            self.call_phone.set_long_mode(lv.label.LONG_MODE.DOTS)
            self.call_phone.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.call_time = _label(col, F_BODY if small_font else F_BIG, MUTED, 1)
        if lay.compact_call:
            # Keep the timer's box fixed as its digits change. On the short
            # landscape card it shares the first row with the call state.
            self.call_time.set_size(cw // 2 if beside else cw, F_BODY.get_line_height())
            if beside:
                self.call_time.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
                self.call_time.align(lv.ALIGN.TOP_RIGHT, 0, 0)
            self.call_time.set_style_text_align(lv.TEXT_ALIGN.RIGHT if beside else lv.TEXT_ALIGN.CENTER, 0)
        self.call_note = _label(col, F_TINY if small_font else F_SMALL, MUTED)
        self.call_note.set_width(cw)
        if lay.size != "large" and not lay.compact_call:
            self.call_note.set_height((F_TINY if small_font else F_SMALL).get_line_height())
            self.call_note.set_long_mode(lv.label.LONG_MODE.DOTS)
        if lay.center:
            for lbl in (self.caller, self.call_note):
                lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        bx, by, ax, ay = lay.call_buttons
        small, big, gap = lay.call_rings
        self._icon_small = small * 3 // 8
        dy = (big - small) // 2

        def button(x, y, d, icon, colour, fn):
            return RingButton(card, x, y, d, BLACK, icon=glyphs.image(icon, d * 3 // 8), on_press=lambda b: fn(),
                              color=colour, ring=1 if d == small else 2, hit=d + 20)

        def caption(x, d, text, width=None):
            lbl = _label(card, F_TINY if small_font else F_SMALL, MUTED)
            lbl.set_text(text)
            if width is not None:
                lbl.set_width(width)
                lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            lbl.update_layout()  # one line, centred under its button
            lbl.set_pos(x + d // 2 - lbl.get_width() // 2, by + big + (4 if small_font else 10))
            return lbl

        # Ringing: decline, then answer.
        self.decline = button(bx, by, big, "hangup", RED, lambda: on["hangup"]())
        self.answer = button(bx + big + gap * 2, by, big, "handset", GREEN, lambda: on["answer"]())
        self.ring_labels = [caption(bx, big, "Decline"), caption(bx + big + gap * 2, big, "Answer")]
        # Answered: mute, where the audio goes, and hang up.
        self.mute = button(ax, ay + dy, small, "mic", 0xDCE3EC, lambda: on["mute"]())
        self.route = button(ax + small + gap, ay + dy, small, "phone", 0xDCE3EC, lambda: on["route"]())
        hx = ax + 2 * (small + gap)
        self.hang = button(hx, ay, big, "hangup", RED, lambda: on["hangup"]())
        width = small + gap - 2 if lay.compact_call else None
        route = "Phone" if lay.compact_call else "Use phone"
        self.call_labels = [caption(ax, small, "Mute", width), caption(ax + small + gap, small, route, width),
                            caption(hx, big, "Hang up", width)]
        _show(card, False)

    def _pairing(self, on):
        lay = self.lay
        cover = lay.cover[2] > 0
        _show(self.pair, on and cover)
        _show(self.steps, on and lay.steps is not None)
        if not on:
            _show(self.para, False)
        _show(self.cover_box, not on and cover)
        _show(self.edge, not on and cover)

    def _playback(self, on, transport=None):
        """Show the progress while a track is loaded; the
        transport while connected."""
        nowplaying.NowPlaying._playback(self, on, transport)
        self._modes_on = on if transport is None else transport
        if self.volume_buttons:
            _show(self.vol, False)
            for button in self.volume_buttons:
                _show(button, self._modes_on)
        self._place_modes()


def switch_header(scope):
    """The shell's header when the calls setting fits in it, else None: a
    short header (a narrow bar) keeps its room for the title."""
    header = getattr(scope, "header", None)
    if header is not None:
        header.update_layout()
        if header.get_width() < HEADER_ROOM:
            return None
    return header


def calls_switch(scope, on, changed, lay=None, root=None):
    """The calls setting, a labelled switch at the right of the shell's
    header, or where *lay* (the screen's `Layout`) keeps room for it in the
    app's area, *on* or off. *changed* gets the new setting each time it's
    flipped. The status line moves to its left. Pass `root` when the app
    area starts inside `scope.root`."""
    header = switch_header(scope)
    parent = header or root or scope.root
    small = lay is not None and lay.size == "small" and header is None
    sw = lv.switch(parent)
    sw.set_size(40, 22) if small else sw.set_size(48, 26)
    sw.set_style_bg_color(lv.color_hex(LINE), lv.PART.MAIN)
    sw.set_style_bg_color(lv.color_hex(TEAL), lv.PART.INDICATOR | lv.STATE.CHECKED)
    sw.set_style_bg_color(lv.color_hex(TEXT), lv.PART.KNOB)
    sw.set_ext_click_area(12)
    if on:
        sw.add_state(lv.STATE.CHECKED)
    _place(scope, header, parent, sw, CALLS_LABEL, lay, small)

    def flipped(e):
        changed(sw.has_state(lv.STATE.CHECKED))

    sw.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)
    return sw


def settings_link(scope, go, lay=None, root=None):
    """A button that opens Settings, where the speaker's calls and texts
    are set, in the calls switch's place. *go* is called when it's tapped.
    Pass `root` when the app area starts inside `scope.root`.
    Returns ``(button, label)``: the label beside it."""
    header = switch_header(scope)
    parent = header or root or scope.root
    small = lay is not None and lay.size == "small" and header is None
    btn = lv.button(parent)
    btn.set_size(72 if small else 88, 22 if small else 26)
    btn.set_style_bg_color(lv.color_hex(LINE), 0)
    btn.set_style_radius(13, 0)
    btn.set_style_shadow_width(0, 0)
    btn.set_ext_click_area(12)
    text = _label(btn, F_TINY if small else F_SMALL, TEXT)
    text.set_text(SETTINGS_TEXT)
    text.center()
    lbl = _place(scope, header, parent, btn, LINK_LABEL, lay, small)
    btn.add_event_cb(lambda e: go(), lv.EVENT.CLICKED, None)
    return btn, lbl


def _place(scope, header, parent, sw, label, lay, small):
    # The control at the right of the header, or in the room *lay* keeps,
    # with *label* at its left and the status line left of that.
    sw.update_layout()
    lbl = _label(parent, F_TINY if small else F_SMALL, SUB)
    lbl.set_text(label)
    where = lay.switch_at if lay is not None else None
    centred = header is None and where is not None and where[0] == "center"
    if small and not centred:
        # Two short lines beside the switch.
        inset = 8 if lay.compact_call else 16
        lbl.set_width(SWITCH_ROOM[1] - sw.get_width() - 10 - inset)
    if centred:
        # A row of its own in the band *where* gives, the label on two
        # lines when one is too wide for it, or a handset in its place.
        _, y, bx, bw = where
        if lay.switch_icon:
            lbl.delete()
            lbl = glyphs.tinted(parent, "handset", 20, lv.color_hex(SUB))
        lbl.update_layout()
        room = bw - 10 - sw.get_width()
        if lbl.get_width() > room:
            lbl.set_width(room)
            lbl.update_layout()
        row = lbl.get_width() + 10 + sw.get_width()
        sw.set_pos(bx + (bw - row) // 2 + row - sw.get_width(), y + (lay.switch_h - sw.get_height()) // 2)
    elif header is not None:
        sw.align(lv.ALIGN.RIGHT_MID, -16, 0)
    else:
        sw.align(lv.ALIGN.TOP_RIGHT, -16 if lay is None else -lay.m - 4, 8 if where is None else where[1])
    lbl.align_to(sw, lv.ALIGN.OUT_LEFT_MID, -10, 0)
    status = getattr(scope, "status", None)
    if status is not None and header is not None:
        # Its text changes after this: right-aligned in a fixed width, it
        # stays clear of the label.
        status.set_width(STATUS_W)
        status.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
        status.align_to(lbl, lv.ALIGN.OUT_LEFT_MID, -24, 0)
    return lbl
