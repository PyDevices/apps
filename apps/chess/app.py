# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The app: the board on screen, the engine behind it, and a friend over the network.

Tap a piece, then a square it may go to; the squares it may reach show as
dots. Against the engine you play the side at the bottom of the board, and
Flip changes sides. A pawn reaching the last row asks what it becomes.
Moves slide, a taken piece fades and a king in check glows.

The panel beside the board (under it on a tall screen) says whose move it
is and how the game ended, and has the buttons: New, Undo (two moves back,
so it's your turn again), Flip, Theme, the engine's Level, and Friend, which
lists the other Chess apps on this network to play. The engine thinks on
applibs.app's worker, so the screen keeps moving while it does.

The theme, the level, your side and the game in progress are kept while the
program runs, so the game is still there when you come back to the app.
"""

import math
import sys

import lvgl as lv
from applibs.ui import look as ui

from . import art, engine
from . import game as _game
from . import net as _net
from .engine import BLACK, QUEEN, WHITE, ticks_diff, ticks_ms

#: How often the animations and the network are looked after, in ms.
TICK_MS = 20
SLIDE_MS = 220
FADE_MS = 260
#: The friend list is refreshed this often while it shows.
SEARCH_MS = 4000

ENGINE = "engine"
FRIEND = "friend"

#: The running app, for a console or a test script. None while it isn't open.
current = None


class _Tween:
    """One animation: a piece sliding, fading or a glow pulsing."""

    def __init__(self, obj, kind, start, end, ms, done=None):
        self.obj = obj
        self.kind = kind
        self.start = start
        self.end = end
        self.ms = ms
        self.done = done
        self.t0 = ticks_ms()

    def step(self, now):
        """Move on; True when finished."""
        t = ticks_diff(now, self.t0)
        if self.kind == "pulse":
            f = 0.5 - 0.5 * math.cos(2 * math.pi * (t % self.ms) / self.ms)
            self.obj.set_style_image_opa(int(self.start + (self.end - self.start) * f), 0)
            return False
        f = 1.0 if t >= self.ms else t / self.ms
        e = 1 - (1 - f) * (1 - f)  # ease out
        if self.kind == "slide":
            (x0, y0), (x1, y1) = self.start, self.end
            self.obj.set_pos(int(x0 + (x1 - x0) * e), int(y0 + (y1 - y0) * e))
        else:  # fade
            self.obj.set_style_image_opa(int(self.start + (self.end - self.start) * f), 0)
        if f >= 1.0:
            if self.done is not None:
                self.done()
            return True
        return False


def _device_name():
    try:
        import boarddev

        return boarddev.name()
    except Exception:
        return "chess"


def _ways(name):
    """The ways this device reaches a friend without turning a radio on,
    and why there are none when there aren't: the network (not in a browser
    page), and in a browser page its Bluetooth chooser, which opens only
    when asked."""
    from . import ble

    ways = []
    why = "no network and no Bluetooth"
    if not ble.BROWSER:
        try:
            ways.append(_net.Match(name))
        except Exception as e:
            why = e
            print("chess: no network: %r" % (e,))
    else:
        try:
            import bledev.auto

            if bledev.auto.backend_name() == "webble":
                ways.append(ble.Guest(name))
        except Exception as e:
            print("chess: no Bluetooth: %r" % (e,))
    return ways, why


def _casting():
    """True while this board sends a stream to a TV or a browser (the
    second screen). On an ESP32-P4 the stream holds most of the internal
    memory Bluetooth needs to start, and Bluetooth starting short of it
    stops the board."""
    if sys.platform != "esp32":
        return False
    try:
        from applibs.app import services
    except ImportError:
        return False
    tv = services.get("secondscreen")
    return tv is not None and getattr(tv, "sink", None) is not None


def _host(name):
    """A board's or computer's Bluetooth side, which turns the radio on and
    waits for a browser page; or None, and why not when it's worth saying."""
    if _casting():
        return None, "Bluetooth stays off while this board casts"
    from . import ble

    try:
        import bledev.auto

        backend = bledev.auto.backend_name()
        if backend is None or backend == "webble":
            return None, None
        return ble.Host(name), None
    except Exception as e:
        print("chess: no Bluetooth: %r" % (e,))
        return None, None


class App:
    """The whole app on *scope*. ``main(scope)`` makes one."""

    def __init__(self, scope):
        global current
        self.scope = scope
        store = getattr(scope, "store", None)
        self.prefs = store() if store is not None else {}
        self.theme_index = self.prefs.get("theme", 0) % len(art.THEMES)
        self.level = self.prefs.get("level", 2)
        if not 0 <= self.level < len(_game.LEVELS):
            self.level = 2
        #: Against the engine: the side you play, at the bottom of the board.
        self.side = self.prefs.get("side", WHITE)
        self.flipped = self.side == BLACK
        self.mode = ENGINE
        self.game = _game.Game()
        for uci in self.prefs.get("moves", ()):
            if self.game.play_uci(uci) is None:
                break
        self.selected = None
        self.tweens = []
        self.pieces = {}  # square -> lv.image
        self.dots = []
        self.thinking = None  # the position the engine is searching
        self._think_serial = 0
        self._think_t0 = 0
        self.match = None
        self.friend = None  # the other player's name in a game over the network
        self.my_colour = WHITE
        self._invite = None
        self._asking = None  # who asked for the game on screen now
        self._overlay = None
        self._trash = []
        self._searching = False
        self._search_t = 0
        self._found = []
        self._hosting = False  # Bluetooth has been asked for, by Friend
        self.status = ui.status(scope)
        scope.root.remove_flag(lv.obj.FLAG.SCROLLABLE)  # the glow may hang over the edge
        scope.root.set_style_bg_color(ui.BG, 0)
        scope.root.set_style_bg_opa(lv.OPA.COVER, 0)

        self._layout()
        self.pictures = art.Pictures(art.THEMES[self.theme_index], self.sq)
        self._build()
        self.sync()
        self.timer = scope.every(TICK_MS, self._tick)
        scope.on_close(self.close)
        current = self
        self._maybe_think()
        # Advertise this game on the network soon after the board shows, so
        # a friend's list finds it before anyone taps Friend here.
        scope.after(800, lambda _t=None: self._open_match(quiet=True))

    # --- layout ------------------------------------------------------------

    def _layout(self):
        scope = self.scope
        # Places are in the app's root, which may start below a status bar;
        # a touch comes in screen coordinates, so keep where the root is.
        rect = scope.rect or (0, 0, scope.size[0], scope.size[1])
        self.origin = (rect[0], rect[1])
        rx, ry, rw, rh = 0, 0, rect[2], rect[3]
        pad = 4 if min(rw, rh) < 300 else 10
        if rw >= rh:
            side_w = max(120, rw // 4)
            board = min(rh - 2 * pad, rw - side_w - 3 * pad)
            self.sq = max(16, board // 8)
            b = self.sq * 8
            self.bx = rx + pad
            self.by = ry + (rh - b) // 2
            # Without a status bar the status line sits at the top right: start below it.
            top = pad if getattr(scope, "status", None) is not None else pad + ui.small.line_height + 4
            self.panel = (self.bx + b + pad, ry + top, rx + rw - (self.bx + b + pad) - pad, rh - top - pad)
            self.wide = True
            self.info_lines = 2
        else:
            # Under the board: the turn, two lines of moves and two rows of buttons.
            small = rw < 300 or rh < 480
            self.button_h = (30 if rh < 300 else 34) if small else 44
            # The smallest screens get one line of moves, to leave the board room.
            self.info_lines = 1 if rh < 300 else 2
            text = (ui.tiny if small else ui.big).line_height + self.info_lines * (ui.tiny if small else ui.small).line_height
            board = min(rw - 2 * pad, rh - text - 2 * self.button_h - 4 * pad - 8)
            self.sq = max(16, board // 8)
            b = self.sq * 8
            self.bx = rx + (rw - b) // 2
            self.by = ry + pad
            self.panel = (rx + pad, self.by + b + pad, rw - 2 * pad, ry + rh - (self.by + b + pad) - pad)
            self.wide = False

    def xy(self, square):
        """The top left of *square* on screen."""
        col = square % 10 - 1
        row = 9 - square // 10
        if self.flipped:
            col = 7 - col
            row = 7 - row
        return self.bx + col * self.sq, self.by + row * self.sq

    def square_at(self, x, y):
        """The square under screen point (*x*, *y*), or None."""
        col = (x - self.bx) // self.sq
        row = (y - self.by) // self.sq
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        if self.flipped:
            col = 7 - col
            row = 7 - row
        return (9 - row) * 10 + col + 1

    # --- building the screen -------------------------------------------------

    def _build(self):
        root = self.scope.root
        theme = self.pictures.theme
        sq = self.sq
        self.board_img = lv.image(root)
        self.board_img.set_src(self.pictures.board())
        self.board_img.set_pos(self.bx, self.by)
        self.board_img.add_flag(lv.obj.FLAG.CLICKABLE)
        self.board_img.add_event_cb(self._on_board, lv.EVENT.PRESSED, None)
        # Marks for the last move and the selected piece, under the pieces.
        self.marks = []
        for _ in range(3):
            m = ui.plain(lv.obj(root))
            m.set_size(sq, sq)
            m.set_style_bg_opa(lv.OPA._40, 0)
            m.remove_flag(lv.obj.FLAG.CLICKABLE)
            m.add_flag(lv.obj.FLAG.HIDDEN)
            self.marks.append(m)
        self._mark_colour(theme)
        self.glow = lv.image(root)
        self.glow.set_src(self.pictures.glow())
        self.glow.remove_flag(lv.obj.FLAG.CLICKABLE)
        self.glow.add_flag(lv.obj.FLAG.HIDDEN)
        self.glow_tween = None
        self.layer = ui.plain(lv.obj(root))  # the pieces and dots go in here, over the marks
        self.layer.set_pos(0, 0)
        self.layer.set_size(self.scope.size[0], self.scope.size[1])
        self.layer.remove_flag(lv.obj.FLAG.CLICKABLE)
        self._build_panel()

    def _mark_colour(self, theme):
        c = lv.color_hex(theme.mark)
        for m in self.marks[:2]:
            m.set_style_bg_color(c, 0)
            m.set_style_bg_opa(lv.OPA._30, 0)
        self.marks[2].set_style_bg_color(c, 0)
        self.marks[2].set_style_bg_opa(lv.OPA._60, 0)

    def _build_panel(self):
        px, py, pw, ph = self.panel
        small = (pw < 160 or ph < 200) if self.wide else self.button_h < 40
        self.small_text = small
        font = ui.small if small else ui.font
        self.turn_label = ui.label(self.scope.root, "", ui.tiny if small else ui.big, ui.WHITE)
        self.turn_label.set_height((ui.tiny if small else ui.big).line_height * (2 if self.wide else 1))
        self.turn_label.set_pos(px, py)
        self.turn_label.set_width(pw)
        self.turn_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.info_label = ui.label(self.scope.root, "", ui.tiny if small else ui.small, ui.MUTED)
        self.info_label.set_width(pw)
        self.info_label.set_long_mode(lv.label.LONG_MODE.WRAP if self.info_lines > 1 else lv.label.LONG_MODE.DOTS)
        if self.info_lines == 1:
            self.info_label.set_height((ui.tiny if small else ui.small).line_height)
        names = (("New", self.new_game), ("Undo", self.undo), ("Flip", self.flip),
                 ("Theme", self.next_theme), ("Level", self.next_level), ("Friend", self.friend_button))
        self.buttons = {}
        gap = 4
        turn_font = ui.tiny if small else ui.big
        info_font = ui.tiny if small else ui.small
        if self.wide:
            self.info_label.set_pos(px, py + 2 * turn_font.line_height + 2)
            top = py + 2 * turn_font.line_height + 2 * info_font.line_height + 8
            cols = 2 if pw >= 110 else 1
            bw = (pw - gap * (cols - 1)) // cols
            rows = (len(names) + cols - 1) // cols
            bh = max(22, min(48, (py + ph - top - gap * (rows - 1)) // rows))
            for i, (text, cb) in enumerate(names):
                b, lbl = ui.button(self.scope.root, text, cb, bw, bh, font, ui.PANEL)
                b.set_style_radius(8, 0)
                b.set_style_pad_all(0, 0)
                b.set_pos(px + (i % cols) * (bw + gap), top + (i // cols) * (bh + gap))
                self.buttons[text] = (b, lbl)
        else:
            self.info_label.set_pos(px, py + turn_font.line_height + 4)
            cols = 3
            bw = (pw - gap * (cols - 1)) // cols
            bh = self.button_h
            top = py + ph - 2 * bh - gap
            for i, (text, cb) in enumerate(names):
                b, lbl = ui.button(self.scope.root, text, cb, bw, bh, font, ui.PANEL)
                b.set_style_radius(8, 0)
                b.set_pos(px + (i % cols) * (bw + gap), top + (i // cols) * (bh + gap))
                self.buttons[text] = (b, lbl)

    # --- drawing the game ----------------------------------------------------

    def sync(self):
        """Put every piece where the game has it, with no animation."""
        for img in self.pieces.values():
            img.delete()
        self.pieces = {}
        for t in self.tweens:
            if t.kind == "fade" and t.done is not None:
                t.done()
        self.tweens = [t for t in self.tweens if t.kind == "pulse"]
        for square, code in self.game.squares():
            self._place(square, code)
        self._show_marks()
        self._show_dots()
        self._show_check()
        self._show_text()

    def _place(self, square, code):
        img = lv.image(self.layer)
        img.set_src(self.pictures.piece(code))
        img.remove_flag(lv.obj.FLAG.CLICKABLE)
        x, y = self.xy(square)
        img.set_pos(x, y)
        self.pieces[square] = img
        return img

    def _animate(self, move):
        """Slide what *move* moved and fade what it took."""
        if move.captured and move.captured in self.pieces:
            gone = self.pieces.pop(move.captured)
            self.tweens.append(_Tween(gone, "fade", 255, 0, FADE_MS, gone.delete))
        img = self.pieces.pop(move.frm, None)
        if img is None:
            self.sync()
            return
        self.pieces[move.to] = img
        start = self.xy(move.frm)
        img.move_foreground()

        def landed():
            if move.promotion and self.pieces.get(move.to) is img:
                img.set_src(self.pictures.piece(move.promotion))

        self.tweens.append(_Tween(img, "slide", start, self.xy(move.to), SLIDE_MS, landed))
        if move.rook:
            rs, re = move.rook
            rook = self.pieces.pop(rs, None)
            if rook is not None:
                self.pieces[re] = rook
                self.tweens.append(_Tween(rook, "slide", self.xy(rs), self.xy(re), SLIDE_MS))

    def _show_marks(self):
        last = self.game.last
        for i, square in enumerate((last.frm, last.to) if last else (None, None)):
            m = self.marks[i]
            if square is None:
                m.add_flag(lv.obj.FLAG.HIDDEN)
            else:
                m.set_pos(*self.xy(square))
                m.remove_flag(lv.obj.FLAG.HIDDEN)
        m = self.marks[2]
        if self.selected is None:
            m.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            m.set_pos(*self.xy(self.selected))
            m.remove_flag(lv.obj.FLAG.HIDDEN)

    def _show_dots(self):
        for d in self.dots:
            d.delete()
        self.dots = []
        if self.selected is None:
            return
        sq = self.sq
        for target in self.game.targets(self.selected):
            d = ui.plain(lv.obj(self.layer))
            d.remove_flag(lv.obj.FLAG.CLICKABLE)
            d.set_style_radius(lv.RADIUS_CIRCLE, 0)
            x, y = self.xy(target)
            if self.game.piece(target):
                # A ring round a piece that can be taken.
                d.set_size(sq - 4, sq - 4)
                d.set_pos(x + 2, y + 2)
                d.set_style_border_width(max(2, sq // 14), 0)
                d.set_style_border_color(lv.color_hex(0x000000), 0)
                d.set_style_border_opa(lv.OPA._50, 0)
            else:
                r = max(6, sq // 3)
                d.set_size(r, r)
                d.set_pos(x + (sq - r) // 2, y + (sq - r) // 2)
                d.set_style_bg_color(lv.color_hex(0x000000), 0)
                d.set_style_bg_opa(lv.OPA._40, 0)
            self.dots.append(d)

    def _show_check(self):
        if self.game.in_check() and self.game.result is None or (self.game.result and self.game.result[0] == "checkmate"):
            k = self.game.king(self.game.turn)
            x, y = self.xy(k)
            off = (self.sq * 3 // 2 - self.sq) // 2
            self.glow.set_pos(x - off, y - off)
            self.glow.remove_flag(lv.obj.FLAG.HIDDEN)
            if self.glow_tween is None:
                self.glow_tween = _Tween(self.glow, "pulse", 110, 255, 1200)
                self.tweens.append(self.glow_tween)
        else:
            self.glow.add_flag(lv.obj.FLAG.HIDDEN)
            if self.glow_tween is not None:
                self.tweens = [t for t in self.tweens if t is not self.glow_tween]
                self.glow_tween = None

    def _show_text(self):
        g = self.game
        colour = "White" if g.turn == WHITE else "Black"
        if g.result is not None:
            turn = g.outcome()
        elif self.thinking is not None:
            turn = "%s thinking..." % _game.LEVELS[self.level][0]
        elif self.mode == FRIEND:
            if g.turn == self.my_colour:
                turn = "Your move" + (" (check)" if g.in_check() else "")
            else:
                turn = "Their move"
        else:
            turn = "%s to move" % colour + (": check" if g.in_check() else "")
        self.turn_label.set_text(turn)
        moves = g.moves[-2:]
        line = ""
        if moves:
            n = len(g.moves) - len(moves)
            parts = []
            for i, m in enumerate(moves):
                ply = n + i
                if ply % 2 == 0:
                    parts.append("%d. %s" % (ply // 2 + 1, m.san))
                elif not parts:
                    parts.append("%d... %s" % (ply // 2 + 1, m.san))
                else:
                    parts.append(m.san)
            line = " ".join(parts)
        if self.mode == FRIEND:
            who = "vs %s" % self.friend
            if self.match is not None and not self.match.alive:
                who += " (not heard from)"
        else:
            who = "vs %s" % _game.LEVELS[self.level][0]
            if not self.small_text:
                who += ", " + art.THEMES[self.theme_index].name
        self.info_label.set_text(line + (("\n" if self.info_lines > 1 else "   ") if line else "") + who)
        self._label_buttons()

    def _label_buttons(self):
        friend = self.mode == FRIEND
        self.buttons["Undo"][1].set_text("Resign" if friend else "Undo")
        self.buttons["Level"][1].set_text(_game.LEVELS[self.level][0] if not friend else "Level")
        self.buttons["Friend"][1].set_text("Leave" if friend else "Friend")

    # --- input -------------------------------------------------------------

    def _on_board(self, event):
        indev = lv.indev_active()
        if indev is None:
            return
        p = lv.point_t()
        indev.get_point(p)
        self.tap(self.square_at(p.x - self.origin[0], p.y - self.origin[1]))

    def _my_turn(self):
        g = self.game
        if g.result is not None or self.thinking is not None or self._overlay is not None:
            return False
        if self.mode == FRIEND:
            return g.turn == self.my_colour
        return g.turn == self.side

    def tap(self, square):
        """What a tap on *square* does: pick a piece, or move the one picked."""
        if square is None or not self._my_turn():
            return
        g = self.game
        code = g.piece(square)
        if self.selected is not None and square in g.targets(self.selected):
            frm = self.selected
            self.selected = None
            if g.is_promotion(frm, square):
                self._ask_promotion(frm, square)
            else:
                self.move(frm, square)
            return
        if code and (code & 1) == g.turn and g.targets(square):
            self.selected = None if square == self.selected else square
        else:
            self.selected = None
        self._show_marks()
        self._show_dots()

    def move(self, frm, to, promotion=QUEEN, remote=False):
        """Play a move on the board; returns its `game.Move` or None."""
        g = self.game
        ply = len(g.moves)
        m = g.play(frm, to, promotion)
        if m is None:
            return None
        self.selected = None
        self._animate(m)
        self._show_marks()
        self._show_dots()
        self._show_check()
        self._save()
        if self.mode == FRIEND and not remote and self.match is not None:
            self.match.send("move", ply, m.uci)
        self._show_text()
        self._maybe_think()
        return m

    def _ask_promotion(self, frm, to):
        sq = self.sq
        size = sq + 8
        colour = self.game.turn
        box = ui.box(self.scope.root, 0, 0, size * 4 + 16, size + 16)
        box.set_style_pad_all(8, 0)
        box.center()
        box.align_to(self.board_img, lv.ALIGN.CENTER, 0, 0)
        for i, kind in enumerate(_game.PROMOTIONS):
            img = lv.image(box)
            img.set_src(self.pictures.piece(kind | colour))
            img.set_pos(i * size + 4, 4)
            img.add_flag(lv.obj.FLAG.CLICKABLE)

            def chose(e, kind=kind):
                self._close_overlay()
                self.move(frm, to, kind)

            img.add_event_cb(chose, lv.EVENT.CLICKED, None)
        self._overlay = box

    def _close_overlay(self):
        if self._overlay is not None:
            # Deleted on the next tick: the tap that closes it may be one of
            # its own buttons, still in LVGL's hands.
            self._overlay.add_flag(lv.obj.FLAG.HIDDEN)
            self._trash.append(self._overlay)
            self._overlay = None
        self._asking = None

    # --- the buttons -----------------------------------------------------------

    def new_game(self):
        self._stop_thinking()
        if self.mode == FRIEND and self.match is not None:
            self.match.send("new")
        self.game = _game.Game()
        self.selected = None
        self._save()
        self.sync()
        self._maybe_think()

    def undo(self):
        if self.mode == FRIEND:
            if self.game.result is None and self.match is not None:
                self.match.send("resign")
                self.game.finish("resigned", 1 - self.my_colour)
                self.sync()
            return
        self._stop_thinking()
        g = self.game
        # Back to your own move: one ply if the engine hasn't answered yet.
        count = 1 if g.turn != self.side else 2
        g.undo(min(count, len(g.moves)))
        self.selected = None
        self._save()
        self.sync()
        self._maybe_think()

    def flip(self):
        self.flipped = not self.flipped
        if self.mode == ENGINE:
            self._stop_thinking()
            self.side = BLACK if self.flipped else WHITE
            self.prefs["side"] = self.side
        self.selected = None
        self.sync()
        self._maybe_think()

    def next_theme(self):
        self.theme_index = (self.theme_index + 1) % len(art.THEMES)
        self.prefs["theme"] = self.theme_index
        old = self.pictures
        self.pictures = art.Pictures(art.THEMES[self.theme_index], self.sq)
        self.board_img.set_src(self.pictures.board())
        self.glow.set_src(self.pictures.glow())
        self._mark_colour(self.pictures.theme)
        self.sync()
        # Only now is nothing on screen showing the old pictures.
        old.forget()

    def next_level(self):
        if self.mode == FRIEND:
            return
        self.level = (self.level + 1) % len(_game.LEVELS)
        self.prefs["level"] = self.level
        self._show_text()

    def _save(self):
        self.prefs["moves"] = [m.uci for m in self.game.moves] if self.mode == ENGINE else []

    # --- the engine ------------------------------------------------------------

    def _maybe_think(self):
        g = self.game
        if self.mode != ENGINE or g.result is not None or g.turn == self.side or self.thinking is not None:
            return
        _name, depth, ms, noise = _game.LEVELS[self.level]
        pos = g.pos.copy()
        self.thinking = pos
        self._think_serial += 1
        serial = self._think_serial
        self._think_t0 = ticks_ms()
        level = self.level

        def work():
            return pos.think(depth, ms, noise)

        def done(found, error):
            if serial != self._think_serial:
                return
            self.thinking = None
            took = ticks_diff(ticks_ms(), self._think_t0)
            if error is not None:
                self.status.set_text("Engine: %s" % (error,))
                print("chess: engine failed: %r" % (error,))
                self._show_text()
                return
            if found is None:
                self._show_text()
                return
            frm, to, score, depth_done = found
            print("chess: %s %s depth %d, %d nodes, %d ms" % (
                _game.LEVELS[level][0], engine.square_name(frm) + engine.square_name(to), depth_done, pos.nodes, took))
            self.status.set_text("depth %d, %.1f s" % (depth_done, took / 1000))
            self.move(frm, to, QUEEN)

        self._show_text()
        self.scope.worker.submit(work, done, key="chess-think")

    def _stop_thinking(self):
        if self.thinking is not None:
            self.thinking.halt()
            self.thinking = None
            self._think_serial += 1

    # --- two players -----------------------------------------------------------

    def _open_match(self, quiet=False):
        """Start listening for friends. On opening (*quiet*) that's the
        network alone; Bluetooth comes on with Friend, so the app doesn't
        take the radio, or the memory it needs, from someone who never
        looks for a game."""
        if self.scope.closed:
            return False
        name = _device_name()
        ways, why = _ways(name) if self.match is None else ([], None)
        if not quiet and not self._hosting:
            self._hosting = True
            host, why_not = _host(name)
            if host is not None:
                ways.append(host)
            elif why_not is not None:
                self.status.set_text(why_not)
        if self.match is None:
            if not ways:
                if not quiet:
                    self.status.set_text("No network game here: %s" % (why,))
                return False
            self.match = _net.Matches(name, ways)
        else:
            for way in ways:
                self.match.add(way)
        return True

    def friend_button(self):
        if self.mode == FRIEND:
            self.leave()
            return
        if self._overlay is not None:
            self._close_overlay()
            return
        if not self._open_match():
            return
        if not getattr(self.match, "can_find", True) and getattr(self.match, "can_pick", False):
            self._pick()
            return
        self._show_friends()

    def _pick(self):
        # A browser page: its Bluetooth chooser lists the boards and
        # computers playing Chess, and the one picked is asked for a game.
        self._close_overlay()
        bw = self.sq * 8 - 24
        box = ui.box(self.scope.root, self.bx + 12, self.by + 12, bw, self.sq * 8 - 24)
        box.set_style_bg_opa(lv.OPA._90, 0)
        title = ui.label(box, "Play a friend over Bluetooth", ui.small, ui.WHITE)
        title.set_width(bw - 24)
        title.set_long_mode(lv.label.LONG_MODE.WRAP)
        title.set_pos(0, 0)
        self._list_label = ui.label(box, "Pick the board or computer running Chess in the browser's list. You play White.", ui.tiny, ui.MUTED)
        self._list_label.set_width(bw - 24)
        self._list_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self._list_label.set_pos(0, ui.small.line_height * 2 + 2)
        self._list_buttons = []
        close, _ = ui.button(box, "Close", self._close_overlay, None, None, ui.small, ui.KEY)
        close.align(lv.ALIGN.BOTTOM_RIGHT, 0, 0)
        self._overlay = box
        self._invite = "the other player"
        self.match.pick()

    def _show_friends(self):
        self._close_overlay()
        bw = self.sq * 8 - 24
        box = ui.box(self.scope.root, self.bx + 12, self.by + 12, bw, self.sq * 8 - 24)
        box.set_style_bg_opa(lv.OPA._90, 0)
        title = ui.label(box, "Play a friend on this network", ui.small, ui.WHITE)
        title.set_width(bw - 24)
        title.set_long_mode(lv.label.LONG_MODE.WRAP)
        title.set_pos(0, 0)
        self._list_label = ui.label(box, "Looking...", ui.tiny, ui.MUTED)
        self._list_label.set_pos(0, ui.small.line_height * 2 + 2)
        self._list_buttons = []
        close, _ = ui.button(box, "Close", self._close_overlay, None, None, ui.small, ui.KEY)
        close.align(lv.ALIGN.BOTTOM_RIGHT, 0, 0)
        self._overlay = box
        self._search_t = ticks_ms() - SEARCH_MS
        self._found = []

    def _search(self):
        if self._searching or self.match is None:
            return
        self._searching = True
        match = self.match

        def done(found, error):
            self._searching = False
            if error is not None:
                print("chess: search: %r" % (error,))
                return
            self._found = found
            self._fill_friends()

        self.scope.worker.submit(lambda: match.find(timeout=2), done, key="chess-find")

    def _fill_friends(self):
        if self._overlay is None or self._invite is not None:
            return
        for b in self._list_buttons:
            b.delete()
        self._list_buttons = []
        if not self._found:
            self._list_label.set_text("Looking... open Chess on another device on this network.")
            return
        self._list_label.set_text("Tap one to ask for a game. You play White.")
        y = ui.small.line_height * 2 + ui.tiny.line_height + 8
        h = max(28, min(40, self.sq))
        for name, address in self._found[:4]:
            b, _ = ui.button(self._overlay, name, lambda a=address, n=name: self.invite(n, a), self.sq * 8 - 48, h, ui.small, ui.PANEL)
            b.set_style_radius(8, 0)
            b.set_pos(0, y)
            y += h + 4
            self._list_buttons.append(b)

    def invite(self, name, address):
        """Ask the Chess app called *name* at *address* for a game."""
        try:
            self.match.invite(address)
        except Exception as e:
            self.status.set_text("%s didn't answer" % name)
            print("chess: invite: %r" % (e,))
            return
        self._list_label.set_text("Asked %s. Waiting for an answer..." % name)
        for b in self._list_buttons:
            b.delete()
        self._list_buttons = []
        self._invite = name

    def _start_friend_game(self, name, colour):
        self._stop_thinking()
        self._close_overlay()
        self._invite = None
        self.mode = FRIEND
        self.friend = name
        self.my_colour = colour
        self.flipped = colour == BLACK
        self.game = _game.Game()
        self.selected = None
        self.status.set_text("Playing %s" % name)
        self.sync()

    def leave(self):
        """End the game with the friend and go back to the engine."""
        if self.match is not None:
            self.match.send("bye")
            self.match.forget_peer()
        self.mode = ENGINE
        self.friend = None
        self.flipped = self.side == BLACK
        self.game = _game.Game()
        self._save()
        self.sync()
        self._maybe_think()

    def _asked(self, name):
        # Another player asks for a game: they play White.
        self._close_overlay()
        self._asking = name
        box = ui.box(self.scope.root, self.bx + 12, self.by + self.sq * 2, self.sq * 8 - 24, self.sq * 4)
        box.set_style_bg_opa(lv.OPA._90, 0)
        msg = ui.label(box, "%s asks for a game. You'd play Black." % name, ui.small, ui.WHITE)
        msg.set_width(self.sq * 8 - 48)
        msg.set_long_mode(lv.label.LONG_MODE.WRAP)
        h = max(28, min(40, self.sq))

        def accept():
            self.match.send("accept", self.match.name)
            self._start_friend_game(name, BLACK)

        def decline():
            self.match.send("decline", self.match.name)
            self.match.forget_peer()
            self._close_overlay()

        yes, _ = ui.button(box, "Play", accept, None, h, ui.small, ui.ACCENT)
        yes.align(lv.ALIGN.BOTTOM_LEFT, 0, 0)
        no, _ = ui.button(box, "No thanks", decline, None, h, ui.small, ui.KEY)
        no.align(lv.ALIGN.BOTTOM_RIGHT, 0, 0)
        self._overlay = box

    def _network(self):
        match = self.match
        for kind, args in match.poll():
            if kind == "invite" and args:
                # An invite sent again (its answer was lost) must not
                # interrupt the game it started, nor ask twice.
                if (self.mode == FRIEND and match.alive) or self._asking == args[0]:
                    continue
                self._asked(args[0])
            elif kind == "accept" and self._invite is not None:
                self._start_friend_game(args[0] if args else self._invite, WHITE)
            elif kind == "decline" and self._invite is not None:
                self._invite = None
                match.forget_peer()
                if self._overlay is not None:
                    self._list_label.set_text("They said no thanks.")
            elif kind in ("unreachable", "bye") and self._invite is not None and self.mode != FRIEND:
                # The chooser closed, or the link fell before an answer.
                self._invite = None
                match.forget_peer()
                if self._overlay is not None:
                    self._list_label.set_text("No game: %s" % (args[0] if args else "they left"))
            elif self.mode != FRIEND:
                continue
            elif kind == "move" and len(args) == 2:
                ply = int(args[0])
                if ply != len(self.game.moves):
                    continue  # one we've played already
                parsed = _game.parse_uci(args[1])
                if parsed is None or self.game.turn == self.my_colour:
                    continue
                frm, to, promo = parsed
                self.move(frm, to, promo or QUEEN, remote=True)
            elif kind == "resign":
                self.game.finish("resigned", self.my_colour)
                self.sync()
            elif kind == "new":
                self.game = _game.Game()
                self.selected = None
                self.sync()
            elif kind == "bye":
                self.game.finish("left", self.my_colour if self.game.result is None else None)
                self.sync()
        if self.mode == FRIEND:
            alive = match.alive
            if alive != getattr(self, "_was_alive", None):
                self._was_alive = alive
                self._show_text()

    # --- the loop --------------------------------------------------------------

    def _tick(self, _timer=None):
        now = ticks_ms()
        while self._trash:
            self._trash.pop().delete()
        if self.tweens:
            self.tweens = [t for t in self.tweens if not t.step(now)]
        if self.match is not None:
            try:
                self._network()
            except Exception as e:
                print("chess: network: %r" % (e,))
            if (
                self._overlay is not None
                and self._invite is None
                and self.mode != FRIEND
                and getattr(self.match, "can_find", True)
                and ticks_diff(now, self._search_t) >= SEARCH_MS
            ):
                self._search_t = now
                self._search()
        if self.thinking is not None and self.status is not None:
            took = ticks_diff(now, self._think_t0)
            if took > 500 and (took // 100) % 5 == 0:
                self.status.set_text("Thinking %.1f s" % (took / 1000))

    def close(self):
        global current
        self._stop_thinking()
        if self.match is not None:
            try:
                self.match.close()
            except Exception as e:
                print("chess: closing the network: %r" % (e,))
            self.match = None
        # Nothing may show a picture once its pixels are let go.
        for obj in [self.board_img, self.glow, self.layer] + self.marks + self._trash:
            obj.delete()
        self._trash = []
        if self._overlay is not None:
            self._overlay.delete()
            self._overlay = None
        self.pictures.forget()
        current = None
