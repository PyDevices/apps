# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Calculator: Standard, Scientific and Programmer modes and eight unit converters.

Typing replaces the display, ``=`` again repeats the last operation, ``CE``
clears what you are typing and ``C`` clears everything. Each mode keeps its
own memory and history in the app's data folder, so they are there when it
opens again, and tapping a history entry brings its result back to the
display.

The keyboard works as it does on a computer: digits, ``+ - * / . =``, Enter,
Backspace, Esc for ``C``, Delete for ``CE``, ``%``, ``R`` for 1/x, ``Q`` for
x squared, ``@`` for the square root, F9 for the sign, and Ctrl+M, L, R, P and Q
for the memory.
Scientific adds ``S``, ``O`` and ``T`` for sin, cos and tan, ``L`` and ``N``
for log and ln, ``P`` for pi, ``!``, ``^`` and brackets; Programmer types
``A`` to ``F`` and has ``& | ^ ~ < >`` for the logic keys and F5 to F8 for the
base. Ctrl+H opens the history where the screen has no side panel.

A display under 320 by 240 only gets a message. From 320 by 240 the screen is
Standard alone; from 480 by 320 a menu at the top left picks the mode or one
of the converters. The screen only draws and routes keys: the arithmetic is in
``engine``, and the signs a font lacks are drawn by ``glyphs``.
"""

import json

import lvgl as lv

from applibs.ui import look as ui

from . import engine, glyphs

GAP = 4
HISTORY_SIDE = 900  # a screen this wide keeps the history beside the keys
FILE = "calculator.json"
FONTS = (ui.huge, ui.big, ui.font, ui.small, ui.tiny)
# Signs a font might not have: they are drawn as text only if it has them.
_SIGNS = ("×", "÷", "√")
_FALLBACK = {"×": "x", "÷": "/", "√": "sqrt"}
# Control codes a keyboard sends for Ctrl+letter, for a host that can't name
# chords. Ctrl+M and Ctrl+H arrive as Enter and Backspace there.
_CONTROL = {0x0C: "ctrl+l", 0x10: "ctrl+p", 0x11: "ctrl+q", 0x12: "ctrl+r"}


def _width(parent, text, font):
    """The pixels *text* takes in *font*, measured on a label kept off screen."""
    lbl = ui.label(parent, text, font)
    lbl.set_pos(-10000, -10000)
    lbl.update_layout()
    width = lbl.get_width()
    lbl.delete()
    return width


def _dark():
    c = ui.BG
    return (299 * c.red + 587 * c.green + 114 * c.blue) // 1000 < 128


def key_name(code):
    """The `engine.KEYBOARD` name for an LVGL key *code*, or None."""
    names = {lv.KEY.ENTER: "enter", lv.KEY.BACKSPACE: "backspace", lv.KEY.ESC: "escape", lv.KEY.DEL: "delete",
             lv.KEY.NEXT: "tab"}
    if code in names:
        return names[code]
    if code in _CONTROL:
        return _CONTROL[code]
    if 32 <= code < 127:
        return chr(code)
    return None


class Screen:
    """The calculator drawn into *parent*, *w* by *h* pixels.

    *mode* is the mode to open in (None: the one last used, from *path*).
    *modes* puts the mode menu at the top left; without it the screen is
    Standard alone. *path* is the file each mode's memory and history are
    kept in (None keeps nothing). Wide screens put the display on the left
    and the keys on the right; tall ones stack them. On a very wide one the
    history sits beside them; on any other a button opens it over the
    display.
    """

    def __init__(self, parent, w, h, mode=None, modes=True, path=None):
        self.parent = parent
        self.w, self.h = w, h
        self.modes = modes
        self.path = path
        self.saved = None
        self.save_failed = False
        self.menu = None
        self.shown = None  # the history list, open over the display
        self.listening = None
        self.store, last = self._read()
        mode = mode or last
        if not modes or mode not in engine.MODES:
            mode = "standard"
        self.mode = mode
        self.calc = engine.new(mode)
        self.calc.restore(self.store.get(mode, {}))
        self.saved = self._text()
        # A font that lacks a sign draws its missing-glyph box for it.
        box = _width(parent, "ก", ui.small)
        self.has = {ch: _width(parent, ch, ui.small) != box for ch in _SIGNS}
        self._build()

    # -- keeping memory and history ---------------------------------------------

    def _read(self):
        """Every mode's saved state and the mode that was open, from the file."""
        if not self.path:
            return {}, None
        try:
            with open(self.path) as f:
                data = json.load(f)
            store = data["modes"] if "modes" in data else {"standard": data}
            return dict(store), data.get("mode")
        except (OSError, ValueError, TypeError, KeyError):
            return {}, None  # first run, or a damaged file: start empty

    def _text(self):
        self.store[self.mode] = self.calc.snapshot()
        return json.dumps({"mode": self.mode, "modes": self.store})

    def save(self):
        """Write each mode's memory and history, and the mode, if they changed."""
        if not self.path:
            return
        text = self._text()
        if text == self.saved:
            return
        try:
            with open(self.path, "w") as f:
                f.write(text)
            self.saved = text
        except OSError as e:
            # A read-only card shouldn't stop the arithmetic, but say once
            # that memory and history won't be there next time.
            if not self.save_failed:
                self.save_failed = True
                expr = getattr(self, "expr", None)
                if expr is not None:
                    expr.set_text("Can't save memory and history: %s" % (e,))

    # -- building -------------------------------------------------------------

    def _build(self):
        w, h = self.w, self.h
        calc = self.calc
        small = min(w, h) < 300
        self.gap = 2 if small else GAP
        self.pad = 4 if small else 8
        self.root = ui.plain(lv.obj(self.parent))
        self.root.set_size(w, h)
        self.root.set_pos(0, 0)
        pad, gap = self.pad, self.gap
        self.side = w >= HISTORY_SIDE and calc.has_history
        main_w = w - (260 if self.side else 0)
        self.wide = main_w >= h * 13 // 10
        top_h = 32 if small else 40
        mem_h = (28 if small else 34) if calc.memory_keys else 0
        self.catch = ui.plain(lv.obj(self.root))  # takes the keyboard; the buttons sit over it
        self.catch.set_size(w, h)
        cols = len(calc.layout[0])
        rows = len(calc.layout)
        if self.wide:
            left = max(120, main_w * 3 // 8 if cols == 5 else main_w * 2 // 5)
            disp = (pad, 0, left - pad, h)
            grid = (left + pad, pad, main_w - left - 2 * pad, h - 2 * pad)
        else:
            # The more rows a mode has, the more of a tall screen its keys take.
            share = 22 if rows < 7 else 16
            disp_h = h * share // 100
            extra = 0
            if calc.lines:
                extra = len(calc.lines) * 18
            if calc.fields:
                extra = h * 26 // 100
            disp = (pad, 0, main_w - 2 * pad, top_h + disp_h + mem_h + extra)
            grid = (pad, disp[3] + gap, main_w - 2 * pad, h - disp[3] - gap - pad)
        self._display(*disp, top_h=top_h, mem_h=mem_h)
        self._keys(*grid)
        if self.side:
            self._side_history(main_w, h)
        self.refresh()

    def _display(self, x, y, w, h, top_h, mem_h):
        calc = self.calc
        box = ui.plain(lv.obj(self.root))
        box.set_pos(x, y)
        box.set_size(w, h)
        self.box = box
        self.box_rect = (x, y, w, h)
        self.top_h = top_h
        left = 0
        if self.modes:
            burger = lv.button(box)
            burger.set_size(top_h, top_h)
            burger.set_pos(0, 2)
            burger.set_style_bg_opa(lv.OPA.TRANSP, 0)
            burger.set_style_shadow_width(0, 0)
            bars = top_h * 5 // 12
            for i in range(3):
                bar = ui.plain(lv.obj(burger))
                bar.set_size(bars, 2)
                bar.set_style_bg_color(ui.TEXT, 0)
                bar.set_style_bg_opa(lv.OPA.COVER, 0)
                bar.align(lv.ALIGN.CENTER, 0, (i - 1) * (top_h // 6 + 1))
            burger.add_event_cb(lambda e: self._toggle_menu(), lv.EVENT.CLICKED, None)
            left = top_h + 6
        tfont = ui.font if h > 160 else ui.small
        room = w - left - (top_h if calc.has_history and not self.side else 0)
        for tfont in (tfont, ui.small, ui.tiny):
            if _width(box, calc.title, tfont) <= room:
                break
        title = ui.label(box, calc.title, tfont, ui.TEXT)
        title.set_pos(left + (0 if self.modes else 4), 2 + (top_h - tfont.line_height) // 2)
        if not self.side and calc.has_history:
            hb, _ = self._key(box, "history", lv.SYMBOL.LIST, top_h, top_h - 4, ui.small, None)
            hb.set_pos(w - top_h, 2)
        self.mem = {}
        names = calc.memory_keys
        for i, name in enumerate(names):
            mw = w // len(names)
            b, lbl = self._key(box, name, name, mw - 2, mem_h, ui.tiny if mem_h < 30 else ui.small, None)
            b.set_pos(i * mw, h - mem_h)
            self.mem[name] = (b, lbl)
        self.rows = []
        self.fields = []
        lines_h = 0
        if calc.fields:
            self._fields(box, w, h, top_h)
            return
        if calc.lines:
            lines_h = self._lines(box, w, h - mem_h)
        # The expression, then the big line, right aligned over the base lines and the memory row.
        room = h - top_h - mem_h - lines_h
        efont = ui.tiny if room < 90 else ui.small
        self.expr = ui.label(box, "", efont, ui.MUTED)
        self.expr.set_width(w)
        self.expr.set_long_mode(lv.label.LONG_MODE.CLIP)
        self.expr.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
        self.result = ui.label(box, "0", ui.huge, ui.TEXT)
        self.result.set_width(w)
        self.result.set_long_mode(lv.label.LONG_MODE.CLIP)
        self.result.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
        self.result_width = w
        self.expr_font = efont
        self.floor = h - mem_h - lines_h - 2  # the display's bottom edge, over what sits under it

    def _lines(self, box, w, bottom):
        """The rows that show the number in each base; tapping one picks the base."""
        font = ui.tiny if w < 260 else ui.small
        row = font.line_height + 6
        total = row * len(self.calc.lines)
        for i, (name, _text, _active) in enumerate(self.calc.lines):
            b, _ = self._key(box, name, "", w, row, font, None)
            b.set_style_pad_all(0, 0)
            b.set_pos(0, bottom - total + i * row)
            tag = ui.label(b, name, font, ui.MUTED)
            tag.align(lv.ALIGN.LEFT_MID, 4, 0)
            val = ui.label(b, "", font, ui.TEXT)
            val.set_width(w - 12 - _width(box, "BIN ", font))
            val.set_long_mode(lv.label.LONG_MODE.CLIP)
            val.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
            val.align(lv.ALIGN.RIGHT_MID, -4, 0)
            self.rows.append((b, tag, val))
        return total

    def _fields(self, box, w, h, top_h):
        """The converter's two fields: a unit to pick over the number in it."""
        calc = self.calc
        room = h - top_h - 4
        block = room // 2
        dd_h = 32 if block >= 80 else 28
        font = ui.small
        self.result_width = w
        for f in range(2):
            y = top_h + 4 + f * block
            dd = lv.dropdown(box)
            dd.set_options("\n".join(calc.units))
            dd.set_selected(calc.unit[f])
            dd.set_size(w, dd_h)
            dd.set_pos(0, y)
            dd.set_style_text_font(font, 0)
            dd.set_style_bg_color(ui.PANEL, 0)
            dd.set_style_text_color(ui.TEXT, 0)
            dd.set_style_border_color(ui.LINE, 0)
            dd.set_style_pad_top(0, 0)
            dd.set_style_pad_bottom(0, 0)

            def chosen(e, f=f, dd=dd):
                calc.set_unit(f, dd.get_selected())
                self.save()
                self.refresh()

            def opened(e, dd=dd):
                lst = dd.get_list()
                if lst is not None:
                    lst.set_style_text_font(font, 0)
                    lst.set_style_bg_color(ui.CARD, 0)
                    lst.set_style_text_color(ui.TEXT, 0)
                    lst.set_style_border_color(ui.LINE, 0)
                    lst.set_style_bg_color(ui.ACCENT, lv.PART.SELECTED | lv.STATE.CHECKED)
                    lst.set_style_text_color(ui.ink(ui.ACCENT), lv.PART.SELECTED | lv.STATE.CHECKED)
                    lst.set_style_max_height(max(80, self.h - y - dd_h - 8), 0)

            dd.add_event_cb(chosen, lv.EVENT.VALUE_CHANGED, None)
            dd.add_event_cb(opened, lv.EVENT.READY, None)
            vh = block - dd_h - 8
            b = lv.button(box)
            b.set_size(w, vh)
            b.set_pos(0, y + dd_h + 2)
            b.set_style_bg_opa(lv.OPA.TRANSP, 0)
            b.set_style_shadow_width(0, 0)
            b.set_style_radius(8, 0)
            b.set_style_border_width(2, 0)
            b.set_style_pad_all(0, 0)
            b.add_event_cb(lambda e, f=f: self._focus(f), lv.EVENT.CLICKED, None)
            val = ui.label(b, "0", ui.big, ui.TEXT)
            val.set_width(w - 12)
            val.set_long_mode(lv.label.LONG_MODE.CLIP)
            val.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
            val.align(lv.ALIGN.RIGHT_MID, -4, 0)
            self.fields.append((dd, b, val))

    def _focus(self, f):
        self.press("FIELD%d" % f)

    def _key(self, parent, key, text, w, h, font, color):
        def tap(key=key):
            self.press(key)

        b, lbl = ui.button(parent, text, tap, w=w, h=h, font=font, color=color)
        b.set_style_shadow_width(0, 0)
        b.set_style_radius(6 if min(w, h) < 40 else 10, 0)
        if color is None:
            b.set_style_bg_opa(lv.OPA.TRANSP, 0)
            lbl.set_style_text_color(ui.TEXT, 0)
        return b, lbl

    def _keys(self, x, y, w, h):
        rows = self.calc.layout
        gap = self.gap
        cols = len(rows[0])
        cw = (w - gap * (cols - 1)) // cols
        ch = (h - gap * (len(rows) - 1)) // len(rows)
        self.key_font = 0 if ch >= 44 and cw >= 56 else (1 if ch >= 30 else 2)
        # With many columns the function keys read a size smaller than the digits.
        self.lean = 1 if cols >= 5 else 0
        self.dark = _dark()
        self.cell = (cw, ch)
        self.keys = {}
        self.faces = {}
        grid = ui.plain(lv.obj(self.root))
        grid.set_pos(x, y)
        grid.set_size(w, h)
        self.grid = grid
        for r, row in enumerate(rows):
            c = 0
            while c < len(row):
                key = row[c]
                span = 1
                while c + span < len(row) and row[c + span] == key:
                    span += 1
                kw = cw * span + gap * (span - 1)
                b = lv.button(grid)
                b.set_size(kw, ch)
                b.set_pos(c * (cw + gap), r * (ch + gap))
                b.set_style_shadow_width(0, 0)
                b.set_style_radius(6 if min(kw, ch) < 40 else 10, 0)
                b.add_event_cb(lambda e, key=key: self.press(key), lv.EVENT.CLICKED, None)
                self.keys[key] = (b, kw)
                c += span
        for key in self.keys:
            self._dress(key)

    def _color(self, key):
        calc = self.calc
        digit = ui.KEY if self.dark else ui.CARD
        other = ui.PANEL if self.dark else ui.KEY
        if key == "=" or calc.toggled(key):
            return ui.ACCENT
        if key.isdigit() or key == "." or (len(key) == 1 and key in "abcdef"):
            return digit
        return other

    def _dress(self, key):
        """Give *key*'s button its colour and face, drawing the face again only if either changed."""
        calc = self.calc
        b, kw = self.keys[key]
        color = self._color(key)
        markup = calc.label(key)
        old = self.faces.get(key)
        if old is not None and old[0] == markup and old[1] == color:
            return
        if old is not None:
            old[2].delete()
        b.set_style_bg_color(color, 0)
        ink = ui.ink(color)
        cw, ch = self.cell
        digit = key.isdigit() or key in (".", "+", "-", "*", "/", "=") or markup == "BS"
        start = min(self.key_font + (0 if digit else self.lean), len(FONTS) - 1)
        keep = []
        if markup == "BS":
            face = ui.label(b, lv.SYMBOL.BACKSPACE, ui.big, ink)
            face.center()
        else:
            face, fw, _h = glyphs.fit(b, markup, FONTS[start:], ink, kw - 5, ch - 4, keep)
            if fw > kw - 2:  # too long even in the smallest font: the mode has a shorter one
                face.delete()
                face, fw, _h = glyphs.fit(b, calc.short_label(key), FONTS[start:], ink, kw - 5, ch - 4, keep)
            face.align(lv.ALIGN.CENTER, 0, 0)
        self.faces[key] = (markup, color, face, keep)

    # -- the history ----------------------------------------------------------------

    def _panel(self, x, y, w, h):
        panel = ui.box(self.root, x, y, w, h, ui.CARD)
        panel.set_style_border_width(1, 0)
        panel.set_style_border_color(ui.LINE, 0)
        panel.set_style_pad_all(6, 0)
        return panel

    def _side_history(self, x, h):
        """A panel for the history at the right edge, always open."""
        w = self.w - x - self.pad
        self.list = self._history_list(self._panel(x, self.pad, w, h - 2 * self.pad), w - 14, h - 2 * self.pad - 14)

    def _history_list(self, panel, w, h):
        """Title, a Clear button and the column the entries go in (`_fill_history`)."""
        narrow = w < 200
        ui.label(panel, "History", ui.tiny if narrow else ui.font, ui.TEXT).set_pos(2, 6 if narrow else 2)
        cw = 48 if narrow else 72
        clear, _ = self._key(panel, "clear history", "Clear", cw, 28 if narrow else 30, ui.tiny if narrow else ui.small, ui.PANEL)
        clear.set_pos(w - cw, 0)
        col = ui.plain(lv.obj(panel))
        col.set_pos(0, 38)
        col.set_size(w, h - 38)
        col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        col.add_flag(lv.obj.FLAG.SCROLLABLE)
        col.set_style_pad_row(8, 0)
        self.list_width = w - 8
        return col

    def _fill_history(self):
        col = self.list
        col.clean()
        entries = self.calc.history
        if not entries:
            ui.label(col, "No history yet", ui.small, ui.MUTED)
            return
        for expr, result in reversed(entries):
            # An entry is a button: tapping it brings its result back to the display.
            b = lv.button(col)
            b.set_width(self.list_width)
            b.set_height(lv.SIZE_CONTENT)
            b.set_style_bg_opa(lv.OPA.TRANSP, 0)
            b.set_style_shadow_width(0, 0)
            b.set_style_pad_all(2, 0)
            b.set_style_pad_row(0, 0)
            b.set_flex_flow(lv.FLEX_FLOW.COLUMN)
            b.add_event_cb(lambda e, result=result: self.recall(result), lv.EVENT.CLICKED, None)
            for text, font, color in ((expr, ui.small, ui.MUTED), (result, ui.big, ui.TEXT)):
                text = self._ascii(text)
                for font in (font, ui.font, ui.small, ui.tiny):
                    if _width(self.root, text, font) <= self.list_width - 8:
                        break
                lbl = ui.label(b, text, font, color)
                lbl.set_width(self.list_width - 4)
                lbl.set_long_mode(lv.label.LONG_MODE.CLIP)
                lbl.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)

    def _toggle_history(self):
        if self.side or not self.calc.has_history:
            return
        if self.shown is not None:
            self.shown.delete()
            self.shown = None
            return
        x, y, w, h = self.box_rect
        top = self.top_h + 4
        self.shown = self._panel(x, y + top, w, h - top)
        self.list = self._history_list(self.shown, w - 14, h - top - 14)
        self._fill_history()

    def recall(self, text):
        """Bring a history entry's result *text* back to the display and close the list."""
        self.calc.recall(text)
        if self.shown is not None:
            self.shown.delete()
            self.shown = None
        self.save()
        self.refresh()

    # -- the mode menu -----------------------------------------------------------

    def _toggle_menu(self):
        if self.menu is not None:
            self.menu.delete()
            self.menu = None
            return
        row = 40 if min(self.w, self.h) >= 400 else 30
        width = min(self.box_rect[2], 240)
        top = self.top_h + 4
        items = sum(len(names) + (1 if heading else 0) for heading, names in engine.MENU)
        height = min(row * items + 8, self.h - top - self.pad)
        menu = self._panel(self.pad, top, width, height)
        menu.set_style_pad_all(0, 0)
        menu.add_flag(lv.obj.FLAG.SCROLLABLE)
        font = ui.font if row > 32 else ui.small
        y = 4
        for heading, names in engine.MENU:
            if heading:
                lbl = ui.label(menu, heading, ui.tiny if row <= 32 else ui.small, ui.MUTED)
                lbl.set_pos(10, y + 6)
                y += row
            for name in names:
                current = name == self.mode
                b, _ = self._key(menu, "mode " + name, engine.MODES[name].title, width - 8, row - 2, font,
                                 ui.ACCENT if current else None)
                b.set_pos(2, y)
                y += row
        self.menu = menu

    def pick_mode(self, name):
        """Switch to mode *name*, keeping what each mode has remembered."""
        if name not in engine.MODES:
            raise ValueError("no mode named %r" % (name,))
        self.save()
        self.root.delete()
        self.menu = self.shown = None
        self.mode = name
        self.calc = engine.new(name)
        self.calc.restore(self.store.get(name, {}))
        self._build()

    # -- running ----------------------------------------------------------------

    def press(self, key):
        """A calculator key, or one of the screen's: ``"history"``, ``"clear history"``, ``"mode <name>"``."""
        if key == "history":
            self._toggle_history()
        elif key == "clear history":
            self.calc.clear_history()
            self.save()
            self._fill_history()
        elif key.startswith("mode "):
            if key[5:] == self.mode:
                self._toggle_menu()
            else:
                self.pick_mode(key[5:])
        else:
            self.calc.press(key)
            self.save()
            self.refresh()

    def press_name(self, name):
        """A computer keyboard's key, by its `engine.KEYBOARD` name."""
        key = engine.key_for(name, self.calc)
        if key is not None:
            self.press(key)

    def wire_keyboard(self):
        """Send the keyboard's keys to `press_name`.

        Where the host can name chords (Ctrl+M, F9, Esc) they come from it;
        otherwise from LVGL's key events, which lose Ctrl+M and Ctrl+H.
        """
        from applibs.app import keys

        keys.join(self.catch, ring=False)
        try:
            from appdev import lvgl as host

            listen = host.on_key
            self.hush = host.off_key
        except (ImportError, AttributeError):
            listen = None
        if listen is not None:
            self.listening = lambda chord, event: self.press_name(chord)
            listen(self.listening)
        else:
            def on_key(event):
                name = key_name(event.get_key())
                if name:
                    self.press_name(name)

            self.catch.add_event_cb(on_key, lv.EVENT.KEY, None)
        if lv.group_get_default() is not None:
            lv.group_focus_obj(self.catch)

    def close(self):
        """Save, and stop listening to the keyboard."""
        self.save()
        if self.listening is not None:
            self.hush(self.listening)
            self.listening = None

    def refresh(self):
        calc = self.calc
        if calc.fields:
            self._refresh_fields()
        else:
            self._refresh_display()
        held = lv.OPA.COVER if calc.has_memory else lv.OPA._40
        for name in ("MC", "MR"):
            if name in self.mem:
                self.mem[name][0].set_style_opa(held, 0)
        for key, (b, _kw) in self.keys.items():
            self._dress(key)
            b.set_style_opa(lv.OPA.COVER if calc.enabled(key) else lv.OPA._40, 0)
        if self.side or self.shown is not None:
            self._fill_history()

    def _refresh_display(self):
        calc = self.calc
        text = calc.display
        self.expr.set_text(self._ascii(calc.expression))
        self.result.set_text(self._ascii(text))
        font = self._fit(text)
        self.result.set_style_text_font(font, 0)
        self.result.set_style_text_color(ui.BAD if calc.error else ui.TEXT, 0)
        lines = 1
        if calc.error and _width(self.root, text, font) > self.result_width - 4:
            # An error is a sentence: let it wrap rather than shrink past reading.
            lines = 2 if _width(self.root, text, font) < 2 * (self.result_width - 12) else 3
            self.result.set_long_mode(lv.label.LONG_MODE.WRAP)
        else:
            self.result.set_long_mode(lv.label.LONG_MODE.CLIP)
        top = self.floor - lines * font.line_height
        self.result.set_pos(0, top)
        self.expr.set_pos(0, top - self.expr_font.line_height - 2)
        for (b, tag, val), (name, line, active) in zip(self.rows, calc.lines):
            val.set_text(self._tail(line, val))
            tag.set_style_text_color(ui.ACCENT if active else ui.MUTED, 0)
            val.set_style_text_color(ui.TEXT if active else ui.MUTED, 0)

    def _refresh_fields(self):
        calc = self.calc
        for (dd, b, val), (text, _unit, active) in zip(self.fields, calc.fields):
            val.set_text(text)
            font = self._fit(text, big=True)
            val.set_style_text_font(font, 0)
            b.set_style_border_color(ui.ACCENT if active else ui.LINE, 0)
        for f, (dd, _b, _val) in enumerate(self.fields):
            if dd.get_selected() != calc.unit[f]:
                dd.set_selected(calc.unit[f])

    def _tail(self, text, label):
        """*text* cut from the left, if need be, to fit *label*: the low digits are the ones to read."""
        font = label.get_style_text_font(0)
        room = label.get_width()
        while len(text) > 1 and _width(self.root, text, font) > room:
            text = text[1:]
        return text

    def _ascii(self, text):
        for ch in _SIGNS:
            if not self.has[ch]:
                text = text.replace(ch, _FALLBACK[ch])
        return text

    def _fit(self, text, big=False):
        """The largest font that holds *text* across the display."""
        if self.calc.error:
            return ui.small if self.result_width > 200 else ui.tiny
        for font in (FONTS if self.h >= 500 else FONTS[1:]) if big else FONTS:
            if _width(self.root, self._ascii(text), font) <= self.result_width - 16:
                return font
        return ui.tiny


def _display_size():
    disp = lv.display_get_default()
    return disp.get_horizontal_resolution(), disp.get_vertical_resolution()


def main(scope):
    w, h = scope.size
    tier = engine.tier(*_display_size())
    if tier is None:
        ui.missing(scope, "Display too small", "Calculator needs a display at least 320 by 240 pixels.")
        return
    from applibs.app.data import join

    screen = Screen(scope.root, w, h, modes=tier == "full", path=join(scope.data_dir, FILE))
    screen.wire_keyboard()
    scope.on_close(screen.close)
