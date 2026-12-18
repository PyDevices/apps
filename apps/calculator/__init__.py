# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Calculator: a pocket calculator with a memory row, a history and a mode menu.

Typing replaces the display, ``=`` again repeats the last operation, ``CE``
clears what you are typing and ``C`` clears everything. Memory and history
are kept in the app's data folder, so they are there when it opens again.
The keyboard works as it does on a computer: digits, ``+ - * / . =``, Enter,
Backspace, Esc for ``C``, Delete for ``CE``, ``%``, ``R`` for 1/x, ``Q`` for
x squared, ``@`` for the square root, and Ctrl+L, R, P and Q for the memory.

A display under 320 by 240 only gets a message. From 320 by 240 the screen is
Standard alone; from 480 by 320 a menu at the top left picks the mode. The
screen only draws and routes keys: the arithmetic is in ``engine``.
"""

import json

import lvgl as lv

from applibs.ui import look as ui

from . import engine

GAP = 4
HISTORY_SIDE = 900  # a screen this wide keeps the history beside the keys
FILE = "calculator.json"

_SYMBOLS = {"*": "x", "NEG": "+/-", "SQR": "x2", "SQRT": "sqrt", "INV": "1/x", "PCT": "%"}
_FANCY = {"*": "×", "/": "÷", "SQR": "x²", "SQRT": "√x"}
# Control codes a keyboard sends for Ctrl+letter. Ctrl+M and Ctrl+H arrive as
# Enter and Backspace, so they can't be told apart here.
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
    names = {lv.KEY.ENTER: "enter", lv.KEY.BACKSPACE: "backspace", lv.KEY.ESC: "escape", lv.KEY.DEL: "delete"}
    if code in names:
        return names[code]
    if code in _CONTROL:
        return _CONTROL[code]
    if 32 <= code < 127:
        return chr(code)
    return None


class Screen:
    """The calculator drawn into *parent*, *w* by *h* pixels.

    *modes* puts the mode menu at the top left. *path* is the file memory and
    history are kept in (None keeps nothing). Wide screens put the display on
    the left and the keys on the right; tall ones stack them. On a very wide
    one the history sits beside them; on any other a button opens it over the
    display.
    """

    def __init__(self, parent, w, h, mode="standard", modes=True, path=None):
        self.parent = parent
        self.w, self.h = w, h
        self.calc = engine.new(mode)
        self.mode = mode
        self.modes = modes
        self.path = path
        self.saved = None
        self.menu = None
        self.shown = None  # the history list, open over the display
        # A font without the Latin-1 range draws its missing-glyph box for the multiplication sign.
        self.fancy = _width(parent, "×", ui.small) != _width(parent, "ก", ui.small)
        self._load()
        self._build()

    # -- keeping memory and history ---------------------------------------------

    def _load(self):
        if not self.path:
            return
        try:
            with open(self.path) as f:
                self.calc.restore(json.load(f))
        except (OSError, ValueError):
            pass  # first run, or a damaged file: start empty
        self.saved = json.dumps(self.calc.snapshot())

    def save(self):
        """Write memory and history if they changed."""
        if not self.path:
            return
        text = json.dumps(self.calc.snapshot())
        if text == self.saved:
            return
        try:
            with open(self.path, "w") as f:
                f.write(text)
            self.saved = text
        except OSError:
            pass  # a read-only card shouldn't stop the arithmetic

    # -- building -------------------------------------------------------------

    def _build(self):
        w, h = self.w, self.h
        small = min(w, h) < 300
        self.gap = 2 if small else GAP
        self.pad = 4 if small else 8
        self.root = ui.plain(lv.obj(self.parent))
        self.root.set_size(w, h)
        self.root.set_pos(0, 0)
        pad, gap = self.pad, self.gap
        self.side = w >= HISTORY_SIDE
        main_w = w - (260 if self.side else 0)
        self.wide = main_w >= h * 13 // 10
        top_h = 32 if small else 40
        mem_h = 28 if small else 34
        self.catch = ui.plain(lv.obj(self.root))  # takes the keyboard; the buttons sit over it
        self.catch.set_size(w, h)
        if self.wide:
            left = max(120, main_w * 2 // 5)
            disp = (pad, 0, left - pad, h)
            grid = (left + pad, pad, main_w - left - 2 * pad, h - 2 * pad)
        else:
            disp_h = h * 22 // 100
            disp = (pad, 0, main_w - 2 * pad, top_h + disp_h + mem_h)
            grid = (pad, disp[3] + gap, main_w - 2 * pad, h - disp[3] - gap - pad)
        self._display(*disp, top_h=top_h, mem_h=mem_h)
        self._keys(*grid)
        if self.side:
            self._side_history(main_w, h)
        self.refresh()

    def _display(self, x, y, w, h, top_h, mem_h):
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
        title = ui.label(box, self.calc.title, tfont, ui.TEXT)
        title.set_pos(left + (0 if self.modes else 4), 2 + (top_h - tfont.line_height) // 2)
        if not self.side:
            hb, _ = self._key(box, "history", lv.SYMBOL.LIST, top_h, top_h - 4, ui.small, None)
            hb.set_pos(w - top_h, 2)
        self.mem = {}
        names = self.calc.memory_keys
        mw = w // len(names)
        for i, name in enumerate(names):
            b, lbl = self._key(box, name, name, mw - 2, mem_h, ui.tiny if mem_h < 30 else ui.small, None)
            b.set_pos(i * mw, h - mem_h)
            self.mem[name] = (b, lbl)
        # The expression, then the big line, right aligned over the memory row.
        room = h - top_h - mem_h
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
        self.floor = h - mem_h - 2  # the display's bottom edge, over the memory row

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
        font = ui.big if ch >= 44 and cw >= 56 else (ui.font if ch >= 30 else ui.small)
        dark = _dark()
        digit = ui.KEY if dark else ui.CARD
        other = ui.PANEL if dark else ui.KEY
        self.keys = {}
        grid = ui.plain(lv.obj(self.root))
        grid.set_pos(x, y)
        grid.set_size(w, h)
        for r, row in enumerate(rows):
            for c, key in enumerate(row):
                if key.isdigit() or key == ".":
                    color = digit
                elif key == "=":
                    color = ui.ACCENT
                else:
                    color = other
                b, lbl = self._key(grid, key, self._label(key), cw, ch, font if key != "BS" else ui.big, color)
                b.set_pos(c * (cw + gap), r * (ch + gap))
                self.keys[key] = (b, lbl)
        self.keys["BS"][1].set_text(lv.SYMBOL.BACKSPACE)

    def _label(self, key):
        table = _FANCY if self.fancy else {}
        return table.get(key) or _SYMBOLS.get(key) or key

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
            for text, font, color in ((expr, ui.small, ui.MUTED), (result, ui.big, ui.TEXT)):
                lbl = ui.label(col, self._ascii(text), font, color)
                lbl.set_width(self.list_width)
                lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
                lbl.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)

    def _toggle_history(self):
        if self.side:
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

    # -- the mode menu -----------------------------------------------------------

    def _toggle_menu(self):
        if self.menu is not None:
            self.menu.delete()
            self.menu = None
            return
        row = 40 if min(self.w, self.h) >= 300 else 32
        width = min(self.box_rect[2], 220)
        menu = self._panel(self.pad, self.top_h + 4, width, row * len(engine.MODES) + 8)
        menu.set_style_pad_all(0, 0)
        for i, name in enumerate(engine.MODES):
            mark = "  *" if name == self.mode else ""
            b, _ = self._key(menu, "mode " + name, engine.MODES[name].title + mark, width - 2, row,
                             ui.font if row > 32 else ui.small, None)
            b.set_pos(0, 4 + i * row)
        self.menu = menu

    def pick_mode(self, name):
        """Switch to mode *name*, clearing the screen it was on."""
        self.save()
        self.root.delete()
        self.menu = self.shown = None
        self.mode = name
        self.calc = engine.new(name)
        self._load()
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
        key = engine.key_for(name)
        if key is not None:
            self.press(key)

    def wire_keyboard(self):
        """Send the keyboard's keys to `press_name`."""
        from applibs.app import keys

        def on_key(event):
            name = key_name(event.get_key())
            if name:
                self.press_name(name)

        keys.join(self.catch, ring=False)
        self.catch.add_event_cb(on_key, lv.EVENT.KEY, None)
        if lv.group_get_default() is not None:
            lv.group_focus_obj(self.catch)

    def refresh(self):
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
        held = lv.OPA.COVER if calc.has_memory else lv.OPA._40
        self.mem["MC"][0].set_style_opa(held, 0)
        self.mem["MR"][0].set_style_opa(held, 0)
        for key, (b, _) in self.keys.items():
            b.set_style_opa(lv.OPA._40 if calc.error and key != "C" else lv.OPA.COVER, 0)
        if self.side or self.shown is not None:
            self._fill_history()

    def _ascii(self, text):
        if self.fancy:
            return text
        return text.replace("×", "x").replace("÷", "/").replace("√", "sqrt")

    def _fit(self, text):
        """The largest font that holds *text* across the display."""
        if self.calc.error:
            return ui.small if self.result_width > 200 else ui.tiny
        for font in (ui.huge, ui.big, ui.font, ui.small, ui.tiny):
            if _width(self.root, self._ascii(text), font) <= self.result_width - 4:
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
    scope.on_close(screen.save)
