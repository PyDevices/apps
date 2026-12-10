# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Dial the phone, and read and answer its texts, from the receiver's screen.

`Phone` is a panel over the whole app area with two pages: the keypad, which
dials a number or calls the last one again, and the texts that came while
the speaker ran, each opening to be read in full and answered. `TextCard`
is the banner a new text shows along the bottom of the player; a tap on it
opens that text in the panel.

Neither talks to Bluetooth. The app hands them *on*: ``"dial"`` (a number,
or None to call the last one again), ``"texts"`` (returns the speaker's
list), ``"read"`` (takes a text, returns it whole) and ``"reply"`` (a text
and the words). Each may raise OSError, and the panel shows why.
"""

import lvgl as lv
from multimer import ticks_diff, ticks_ms

from applibs.app import keys
from applibs.ui.controls import glyphs
from applibs.media.nowplaying import BG, F_BIG, F_BODY, F_SMALL, F_TITLE, LINE, MUTED, SUB, TEAL, TEXT
from applibs.media.nowplaying import box as _box
from applibs.media.nowplaying import label as _label
from applibs.media.nowplaying import show as _show

GREEN = 0x66BB6A  # call
KEY_BG = 0x1C2230  # a key, or a text in the list
KEYS = "123456789*0#"
#: The answers a tap sends, before any typing.
QUICK = ("OK", "On my way", "Call you later", "Can't talk now")
#: The longest number the keypad takes.
DIGITS = 24
#: How long the card shows a new text, in milliseconds.
CARD_MS = 15000
#: How long the keypad waits for a call it asked for before it says the
#: phone didn't make one, in milliseconds. A phone refuses without a word.
DIAL_MS = 8000


def _button(parent, text, fn, w, h, font=F_BODY, colour=KEY_BG, fg=TEXT):
    b = lv.button(parent)
    b.set_size(w, h)
    b.set_style_radius(min(h // 2, 14), 0)
    b.set_style_bg_color(lv.color_hex(colour), 0)
    b.set_style_shadow_width(0, 0)
    b.set_style_pad_all(0, 0)
    lbl = _label(b, font, fg)
    lbl.set_text(text)
    lbl.center()
    b.add_event_cb(lambda e: fn(), lv.EVENT.CLICKED, None)
    return b, lbl


def _plain(parent):
    """A see-through box with no scrolling, for laying things out."""
    o = lv.obj(parent)
    o.remove_style_all()
    o.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return o


def who(text):
    """The name a text shows under: its sender's, else their number."""
    return text.get("sender") or text.get("number") or "Unknown"


def inside(w, h, lay=None):
    """``(x, y, w, h, right, below)``: the part of a *w* x *h* area the
    panel uses, the square inside the circle on a round screen (*lay* is
    the screen's `Layout`); where its top row ends, left of a round
    screen's Home button; and the first row clear of that button."""
    if lay is None or not lay.round:
        return 0, 0, w, h, w, 0
    side = min(w, h) * 70 // 100
    x, y = (w - side) // 2, (h - side) // 2
    hx, hy, d = lay.home
    return x, y, side, side, min(x + side, hx - 6), hy + d + 4


def _icon_button(parent, icon, fn, w, h):
    b, lbl = _button(parent, "", fn, w, h)
    lbl.delete()
    img = glyphs.tinted(b, icon, min(20, h - 8), lv.color_hex(TEXT))
    img.center()
    return b


class Phone:
    """The panel, in *root* (*size* pixels), made hidden. `open` shows it
    at a page and `close` hides it. *on* is the module's; *lay* is the
    screen's `Layout`, for a round screen."""

    def __init__(self, root, size, on, lay=None):
        self.on = on
        self.page = None
        self.text = None  # the text open in the reader
        self.number = ""
        self.dialed = None  # (when, number) of a call asked for and not yet seen
        x, y, w, h, right, below = inside(size[0], size[1], lay)
        if lay is None or not lay.round:
            # A square screen's panel keeps the player's margin to its edges.
            m = lay.m if lay is not None else 8
            x, y, w, h, right = x + m, y + m, w - 2 * m, h - 2 * m, right - m
        self.small = h < 260
        panel = self.panel = _box(root, 0, 0, size[0], size[1])
        panel.add_flag(lv.obj.FLAG.CLICKABLE)  # nothing under it takes a touch
        panel.set_style_bg_opa(lv.OPA.COVER, 0)
        panel.set_style_bg_color(lv.color_hex(BG), 0)
        head = 28 if self.small else 40
        font = F_SMALL if self.small else F_BODY
        self.tabs = {}
        room = right - x
        tw = min(120, (room - 8) // 3)
        # Words where they fit, else the keypad, a text and a cross.
        icons = tw < 64
        for i, (page, word, icon) in enumerate((("keypad", "Keypad", "dialpad"), ("texts", "Texts", "message"))):
            fn = lambda p=page: self.show(p)  # noqa: E731
            b = _icon_button(panel, icon, fn, tw, head) if icons else _button(panel, word, fn, tw, head, font)[0]
            b.set_pos(x + i * (tw + 4), y)
            self.tabs[page] = b
        shut, _ = _button(panel, "X" if icons else "Close", self.close, tw, head, font)
        shut.set_pos(right - tw, y)
        top = max(y + head + (4 if self.small else 10), below)
        status_h = F_SMALL.get_line_height()
        # The pages, and the status line under them.
        self.body = (x, top, w, y + h - top - status_h - 2)
        self._build_keypad()
        self._build_texts()
        self._build_reader()
        self.status = _label(panel, F_SMALL, MUTED)
        self.status.set_size(w, status_h)
        self.status.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.status.set_pos(x, y + h - status_h)
        _show(panel, False)

    # -- the pages ----------------------------------------------------------

    def _build_keypad(self):
        x, y, w, h = self.body
        page = self.keypad = _box(self.panel, x, y, w, h)
        wide = w > h * 13 // 10
        if wide:  # the number and its buttons beside the keys
            kw = min(w // 2, h * 3 // 4)
            side = (0, 0, w - kw - 12, h)
            grid = (w - kw, 0, kw, h)
        else:
            nh = h * 2 // 5
            side = (0, 0, w, nh)
            grid = (0, nh + 4, w, h - nh - 4)
        sx, sy, sw, sh = side
        nf = F_TITLE if sh >= 120 else F_BIG
        nl = nf.get_line_height()
        self.shown = _label(page, nf, TEXT)
        self.shown.set_size(sw, nl)
        self.shown.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.shown.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.shown.set_pos(sx, sy)
        acts = (("Delete", self._delete, KEY_BG, TEXT), ("Call", self._call, GREEN, BG),
                ("Redial", self._redial, KEY_BG, TEXT))
        if wide:
            bh = min(48, (sh - nl - 8 - 12) // 3)
            font = F_SMALL if bh < 36 else F_BODY
            for i, (word, fn, colour, fg) in enumerate(acts):
                b, _ = _button(page, word, fn, sw, bh, font, colour, fg)
                b.set_pos(sx, sy + nl + 8 + i * (bh + 6))
        else:
            bh = min(48, sh - nl - 4)
            font = F_SMALL if bh < 36 else F_BODY
            aw = (sw - 12) // 3
            for i, (word, fn, colour, fg) in enumerate(acts):
                b, _ = _button(page, word, fn, aw, bh, font, colour, fg)
                b.set_pos(sx + i * (aw + 6), sy + nl + 4)
        gx, gy, gw, gh = grid
        kw, kh = (gw - 12) // 3, (gh - 18) // 4
        kf = F_BIG if kh >= 40 else F_BODY
        for i, c in enumerate(KEYS):
            b, _ = _button(page, c, lambda c=c: self._key(c), kw, kh, kf)
            b.set_pos(gx + (i % 3) * (kw + 6), gy + (i // 3) * (kh + 6))

    def _build_texts(self):
        x, y, w, h = self.body
        page = self.texts = _box(self.panel, x, y, w, h)
        page.add_flag(lv.obj.FLAG.SCROLLABLE)
        page.set_scroll_dir(lv.DIR.VER)
        page.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        page.set_style_pad_row(6, 0)
        self.empty = _label(page, F_SMALL, MUTED)
        self.empty.set_width(w - 4)
        self.empty.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.empty.set_text("No texts yet. A text the phone gets while the speaker is on shows here.")
        self.rows = []

    def _build_reader(self):
        x, y, w, h = self.body
        page = self.reader = _box(self.panel, x, y, w, h)
        page.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        page.set_style_pad_row(4 if self.small else 8, 0)
        font = F_SMALL if self.small else F_BODY
        name_font = F_BODY if self.small else F_BIG
        bh = 28 if self.small else 40
        bw = 64 if self.small else 90
        row = _plain(page)
        row.set_size(w, bh)
        back, _ = _button(row, "Back", lambda: self.show("texts"), bw, bh, font)
        back.set_pos(0, 0)
        self.from_ = _label(row, name_font, TEXT)
        self.from_.set_size(w - bw - 8, name_font.get_line_height())
        self.from_.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.from_.set_pos(bw + 8, (bh - name_font.get_line_height()) // 2)
        words = self.words = _plain(page)
        words.set_width(w)
        words.set_flex_grow(1)
        words.add_flag(lv.obj.FLAG.SCROLLABLE)
        words.set_scroll_dir(lv.DIR.VER)
        self.body_text = _label(words, font, SUB)
        self.body_text.set_width(w - 8)
        self.body_text.set_long_mode(lv.label.LONG_MODE.WRAP)
        quick = self.quick = _plain(page)
        quick.set_size(w, bh - 4)
        quick.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        quick.set_style_pad_row(4, 0)
        quick.set_style_pad_column(6, 0)
        for said in QUICK:
            b, _ = _button(quick, said, lambda s=said: self._send(s), 10, bh - 4, F_SMALL)
            b.set_width(lv.SIZE_CONTENT)
            b.set_style_pad_hor(10, 0)
        # One row of short answers, those that wrap past it left out, and
        # none where the text would have no room.
        _show(quick, h >= 120)
        quick.update_layout()
        for i in range(quick.get_child_count()):
            if quick.get_child(i).get_y() > 0:
                _show(quick.get_child(i), False)
        line = _plain(page)
        line.set_size(w, bh)
        self.field = lv.textarea(line)
        self.field.set_one_line(True)
        self.field.set_placeholder_text("Write an answer")
        self.field.set_size(w - bw - 6, bh)
        self.field.set_pos(0, 0)
        keys.attach(self.field)
        send, _ = _button(line, "Send", lambda: self._send(self.field.get_text()), bw, bh, font, TEAL, BG)
        send.set_pos(w - bw, 0)

    # -- open and closed ------------------------------------------------------

    @property
    def is_open(self):
        return self.page is not None

    def open(self, page="keypad", text=None):
        """Show the panel at *page* ("keypad" or "texts"), or at *text* (one
        of the speaker's) in the reader."""
        self.panel.move_foreground()
        _show(self.panel, True)
        if text is not None:
            self.read(text)
        else:
            self.show(page)

    def close(self):
        self.page = None
        self.text = None
        self.dialed = None
        _show(self.panel, False)
        keys.hide()

    def show(self, page):
        self.page = page
        self.say("")
        _show(self.keypad, page == "keypad")
        _show(self.texts, page == "texts")
        _show(self.reader, page == "reader")
        for name, b in self.tabs.items():
            lit = name == page or (page == "reader" and name == "texts")
            b.set_style_bg_color(lv.color_hex(LINE if lit else KEY_BG), 0)
        if page == "keypad":
            self._number()
        elif page == "texts":
            self.list_texts()

    def say(self, words):
        self.status.set_text(words)

    def tick(self, typing):
        """Called a few times a second, *typing* True while the on-screen
        keyboard is up: the reader then keeps only its answer line, which
        the keyboard leaves showing."""
        if self.page == "reader":
            _show(self.words, not typing)
            _show(self.quick, not typing)
        # A call that starts closes the panel; one still open hasn't started.
        if self.dialed is not None and ticks_diff(ticks_ms(), self.dialed[0]) >= DIAL_MS:
            number = self.dialed[1]
            self.dialed = None
            if self.page == "keypad":
                self.say("The phone didn't make the call" if number else
                         "The phone didn't call: it may have no last number")

    # -- the keypad -----------------------------------------------------------

    def _number(self):
        # A number too long for the line shows its end, the digits just typed.
        self.shown.set_long_mode(lv.label.LONG_MODE.CLIP if self.number else lv.label.LONG_MODE.DOTS)
        self.shown.set_style_text_align(lv.TEXT_ALIGN.RIGHT if self._long() else lv.TEXT_ALIGN.CENTER, 0)
        self.shown.set_text(self.number or "Enter a number")
        self.shown.set_style_text_color(lv.color_hex(TEXT if self.number else MUTED), 0)

    def _long(self):
        font = self.shown.get_style_text_font(0)
        size = lv.point_t()
        lv.text_get_size(size, self.number, font, 0, 0, 10000, lv.TEXT_FLAG.NONE)
        return size.x > self.shown.get_width()

    def _key(self, c):
        if len(self.number) < DIGITS:
            self.number += c
            self._number()

    def _delete(self):
        self.number = self.number[:-1]
        self._number()

    def _call(self):
        if not self.number:
            self.say("Enter a number first, or tap Redial")
            return
        self._dial(self.number)

    def _redial(self):
        self._dial(None)

    def _dial(self, number):
        try:
            self.on["dial"](number)
        except OSError as e:
            self.say(str(e))
            return
        self.dialed = (ticks_ms(), number)
        self.say("Calling %s" % number if number else "Calling the last number again")

    # -- texts ----------------------------------------------------------------

    def list_texts(self):
        """Make the list again from the speaker's texts."""
        for r in self.rows:
            r.delete()
        self.rows = []
        texts = self.on["texts"]()
        _show(self.empty, not texts)
        w = self.body[2]
        font = F_SMALL if self.small else F_BODY
        for text in texts:
            row = lv.button(self.texts)
            row.set_size(w, lv.SIZE_CONTENT)
            row.set_style_bg_color(lv.color_hex(KEY_BG), 0)
            row.set_style_shadow_width(0, 0)
            row.set_style_radius(10, 0)
            row.set_style_pad_all(6 if self.small else 10, 0)
            row.set_flex_flow(lv.FLEX_FLOW.COLUMN)
            name = _label(row, font, TEXT)
            name.set_size(w - 24, font.get_line_height())
            name.set_long_mode(lv.label.LONG_MODE.DOTS)
            name.set_text(who(text))
            start = _label(row, F_SMALL, MUTED)
            start.set_size(w - 24, F_SMALL.get_line_height() * (1 if self.small else 2))
            start.set_long_mode(lv.label.LONG_MODE.DOTS)
            start.set_text(text.get("text", ""))
            row.add_event_cb(lambda e, t=text: self.read(t), lv.EVENT.CLICKED, None)
            self.rows.append(row)

    def read(self, text):
        """Open *text* in the reader: its start at once, then all of it as
        the phone sends it."""
        self.text = text
        self.show("reader")
        self.from_.set_text(who(text))
        self.body_text.set_text(text.get("text", ""))
        self.field.set_text("")
        if text.get("whole"):
            return
        try:
            text = self.on["read"](text)
        except OSError as e:
            self.say("Showing its start: %s" % e)
            return
        self.body_text.set_text(text.get("text", ""))
        self.from_.set_text(who(text))

    def _send(self, words):
        words = words.strip()
        if not words or self.text is None:
            return
        try:
            self.on["reply"](self.text, words)
        except OSError as e:
            self.say("Not sent: %s" % e)
            return
        self.field.set_text("")
        keys.hide()
        self.say("Sent to %s: %s" % (who(self.text), words))


class TextCard:
    """The banner a new text shows along the bottom of the app area, over
    the player, for `CARD_MS`. *on_open* is called with the text when it's
    tapped. *lay* is `Phone`'s."""

    def __init__(self, root, size, on_open, lay=None):
        x, y, w, h = inside(size[0], size[1], lay)[:4]
        small = h < 260
        ch = 64 if small else 96
        pad = 6 if small else 12
        card = self.card = lv.button(root)
        card.set_size(w - 16, ch)
        card.set_pos(x + 8, y + h - ch - 8)
        card.set_style_bg_color(lv.color_hex(KEY_BG), 0)
        card.set_style_border_color(lv.color_hex(TEAL), 0)
        card.set_style_border_width(1, 0)
        card.set_style_shadow_width(0, 0)
        card.set_style_radius(12, 0)
        card.set_style_pad_all(pad, 0)
        card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.name = _label(card, F_SMALL if small else F_BODY, TEAL)
        self.name.set_size(w - 16 - 2 * pad, (F_SMALL if small else F_BODY).get_line_height())
        self.name.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.start = _label(card, F_SMALL, TEXT)
        self.start.set_size(w - 16 - 2 * pad, F_SMALL.get_line_height() * (1 if small else 2))
        self.start.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.text = None
        self.since = None
        card.add_event_cb(lambda e: self._tapped(on_open), lv.EVENT.CLICKED, None)
        _show(card, False)

    def show(self, text, now):
        """Show *text*, from *now* (``ticks_ms``)."""
        self.text = text
        self.since = now
        self.name.set_text("Text from %s" % who(text))
        self.start.set_text(text.get("text", ""))
        self.card.move_foreground()
        _show(self.card, True)

    def hide(self):
        self.text = None
        _show(self.card, False)

    def _tapped(self, on_open):
        text = self.text
        self.hide()
        if text is not None:
            on_open(text)
