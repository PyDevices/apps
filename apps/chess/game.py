# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A game of chess under the full rules, on the engine's board.

`Game` holds the moves played and knows what is legal, when the game is
over and why: checkmate, stalemate, the fifty-move rule, threefold
repetition or too little material to mate. It writes each move in standard
notation, takes moves back, and plays the engine at a `LEVELS` level.
Nothing here draws or touches the network, so it runs anywhere Python does.
"""

from . import engine
from .engine import (
    BISHOP,
    KING,
    KNIGHT,
    PAWN,
    QUEEN,
    ROOK,
    WHITE,
    square_name,
    square_of,
)

#: The engine's levels: a name, how many plies it looks ahead (0 is the
#: moves' weights alone), how long it may think in ms, and how much noise
#: (in points; a pawn is 20) it adds to each move's score. The first two
#: overlook pieces left hanging, so a beginner can win. On an ESP32-S3 the
#: engine looks at a few hundred positions a second, so there the times,
#: not the depths, set how far the top three see.
LEVELS = (
    ("Beginner", 0, None, 50),
    ("Novice", 1, None, 24),
    ("Casual", 2, 3000, 8),
    ("Club", 3, 4000, 0),
    ("Strong", 8, 5000, 0),
)

#: Why a game ended, by the word `Game.result` carries.
REASONS = {
    "checkmate": "Checkmate",
    "stalemate": "Stalemate",
    "fifty": "Draw by the fifty-move rule",
    "repetition": "Draw by repetition",
    "material": "Draw: not enough to mate",
    "resigned": "Resigned",
    "agreed": "Draw agreed",
    "left": "The other player left",
}

PROMOTIONS = (QUEEN, ROOK, BISHOP, KNIGHT)
LETTERS = {QUEEN: "q", ROOK: "r", BISHOP: "b", KNIGHT: "n"}
PIECE_OF = {"q": QUEEN, "r": ROOK, "b": BISHOP, "n": KNIGHT}
_SAN = {ROOK: "R", KNIGHT: "N", BISHOP: "B", KING: "K", QUEEN: "Q"}


class Move:
    """One move played, with what a screen needs to show it.

    ``frm`` and ``to`` are squares (21 is a1). ``piece`` is what moved and
    ``promotion`` what a pawn became (0 if none). ``captured`` is the square
    of the piece taken (the passed pawn's own square en passant) or 0, and
    ``rook`` is ``(from, to)`` for the rook when castling, else None.
    """

    def __init__(self, frm, to, piece, promotion, captured, rook, san):
        self.frm = frm
        self.to = to
        self.piece = piece
        self.promotion = promotion
        self.captured = captured
        self.rook = rook
        self.san = san

    @property
    def uci(self):
        """``"e2e4"``, or ``"e7e8q"`` for a promotion."""
        return square_name(self.frm) + square_name(self.to) + (LETTERS[self.promotion & 14] if self.promotion else "")

    def __repr__(self):
        return "<Move %s %s>" % (self.uci, self.san)


def parse_uci(text):
    """``(from, to, promotion)`` from ``"e7e8q"``; None when it isn't one."""
    if len(text) not in (4, 5):
        return None
    frm = square_of(text[:2])
    to = square_of(text[2:4])
    promo = PIECE_OF.get(text[4:], 0) if len(text) == 5 else 0
    if frm is None or to is None or (len(text) == 5 and not promo):
        return None
    return frm, to, promo


class Game:
    """A game from *fen* (the usual start by default).

    ``result`` is None while it goes on, else ``(reason, winner)``: a key
    of `REASONS` and `engine.WHITE`, `engine.BLACK` or None for a draw.
    """

    def __init__(self, fen=engine.START):
        self.start = fen
        self.pos = engine.Position(fen)
        self.moves = []
        self.result = None
        self._counts = {}
        self._keys = []
        self._legal = None
        self._remember()

    # --- what the board holds ----------------------------------------------

    @property
    def turn(self):
        """`engine.WHITE` or `engine.BLACK`: whose move it is."""
        return self.pos.to_play

    def piece(self, square):
        """The piece on *square*: 0 for none, else a piece number with the
        colour in its low bit."""
        return self.pos.board[square]

    def squares(self):
        """``[(square, piece), ...]`` for every piece on the board."""
        board = self.pos.board
        return [(i, board[i]) for i in range(21, 99) if board[i] and board[i] != engine.EDGE]

    def in_check(self):
        """True when the side to move is in check."""
        return self.pos.in_check(self.turn)

    def king(self, colour):
        """The square *colour*'s king stands on."""
        k = KING | colour
        board = self.pos.board
        for i in range(21, 99):
            if board[i] == k:
                return i
        return 0

    @property
    def last(self):
        """The last `Move` played, or None."""
        return self.moves[-1] if self.moves else None

    # --- what may be played ------------------------------------------------

    def legal(self):
        """``[(from, to), ...]``: every legal move, a promotion once."""
        if self._legal is None:
            if self.result is not None:
                self._legal = []
            else:
                self._legal = [(mv[1], mv[2]) for mv in self.pos.legal_moves()]
        return self._legal

    def targets(self, square):
        """The squares the piece on *square* may move to."""
        return [e for s, e in self.legal() if s == square]

    def is_promotion(self, frm, to):
        """True when the move takes a pawn to the last row."""
        return (self.pos.board[frm] & 14) == PAWN and (to > 90 or to < 30)

    # --- playing -----------------------------------------------------------

    def play(self, frm, to, promotion=QUEEN):
        """Play a move and return its `Move`; None when it isn't legal.

        *promotion* is the piece a pawn becomes on the last row: `QUEEN`,
        `ROOK`, `BISHOP` or `KNIGHT`.
        """
        if (frm, to) not in self.legal():
            return None
        pos = self.pos
        board = pos.board
        piece = board[frm]
        colour = piece & 1
        promo = 0
        if self.is_promotion(frm, to):
            promo = (promotion & 14) | colour
            if promo & 14 not in PROMOTIONS:
                return None
        san = self._san(frm, to, piece, promo)
        captured = to if board[to] else 0
        rook = None
        undo = pos.make(frm, to, promo or QUEEN)
        if undo[9]:
            captured = undo[9]  # en passant
        if undo[6]:
            rook = (undo[6], undo[7])
        pos.enpassant = undo[4]
        if captured or (piece & 14) == PAWN:
            pos.draw_timeout = 0
        else:
            pos.draw_timeout += 1
        pos.moveno += 1
        pos.to_play = 1 - colour
        pos.prepared = False
        self._legal = None
        move = Move(frm, to, piece, promo, captured, rook, san)
        self.moves.append(move)
        self._remember()
        self._judge()
        if self.result is not None and self.result[0] == "checkmate":
            move.san += "#"
        elif self.in_check():
            move.san += "+"
        return move

    def play_uci(self, text):
        """Play a move written ``"e2e4"`` or ``"e7e8q"``; None when it isn't legal."""
        parsed = parse_uci(text)
        if parsed is None:
            return None
        frm, to, promo = parsed
        if self.is_promotion(frm, to) != bool(promo):
            return None
        return self.play(frm, to, promo or QUEEN)

    def undo(self, count=1):
        """Take back the last *count* moves (they're replayed from the start)."""
        keep = self.moves[: max(0, len(self.moves) - count)]
        self.__init__(self.start)
        for m in keep:
            self.play(m.frm, m.to, m.promotion or QUEEN)

    def finish(self, reason, winner=None):
        """End the game for a reason the board can't see: a resignation,
        an agreed draw, or a player who left."""
        if self.result is None:
            self.result = (reason, winner)
            self._legal = None

    def outcome(self):
        """The result in words, such as ``"Checkmate: White wins"``; "" while it goes on."""
        if self.result is None:
            return ""
        reason, winner = self.result
        if winner is None:
            return REASONS[reason]
        return "%s: %s wins" % (REASONS[reason], "White" if winner == WHITE else "Black")

    def think(self, level, progress=None):
        """The engine's move at *level* (an index into `LEVELS`), as
        ``(from, to, promotion)``; None when there is none. Slow: call it
        off the screen's thread, and `halt` it to stop early."""
        _name, depth, ms, noise = LEVELS[level]
        found = self.pos.think(depth, ms, noise, progress)
        if found is None:
            return None
        frm, to = found[0], found[1]
        return frm, to, (QUEEN if self.is_promotion(frm, to) else 0)

    def halt(self):
        """Stop a `think` running on another thread."""
        self.pos.halt()

    # --- the rules the engine doesn't keep -----------------------------------

    def _key(self):
        # En passant counts towards a repetition only when it could be played.
        pos = self.pos
        ep = pos.enpassant
        if ep:
            pawn = PAWN | pos.to_play
            back = ep - (10 - 20 * pos.to_play)
            if pos.board[back - 1] != pawn and pos.board[back + 1] != pawn:
                ep = 0
        return bytes(pos.board[21:99]) + bytes((pos.to_play, pos.castles, ep))

    def _remember(self):
        key = self._key()
        n = self._counts.get(key, 0) + 1
        self._counts[key] = n
        self._keys.append(key)
        self.pos.current_repetitions = n

    def _judge(self):
        pos = self.pos
        if not self.legal():
            if self.in_check():
                self.result = ("checkmate", 1 - pos.to_play)
            else:
                self.result = ("stalemate", None)
        elif pos.draw_timeout >= 100:
            self.result = ("fifty", None)
        elif pos.current_repetitions >= 3:
            self.result = ("repetition", None)
        elif engine.insufficient_material(pos.board):
            self.result = ("material", None)
        if self.result is not None:
            self._legal = []

    def _san(self, frm, to, piece, promo):
        kind = piece & 14
        board = self.pos.board
        if kind == KING and (frm - to) * (frm - to) == 4:
            return "O-O" if to > frm else "O-O-O"
        capture = board[to] != 0 or (kind == PAWN and (frm - to) % 10 != 0)
        dest = square_name(to)
        if kind == PAWN:
            out = (square_name(frm)[0] + "x" + dest) if capture else dest
            if promo:
                out += "=" + _SAN[promo & 14]
            return out
        # Another piece of the same kind that could go there needs telling apart.
        same_col = same_row = False
        others = [s for s, e in self.legal() if e == to and s != frm and board[s] == piece]
        for s in others:
            if s % 10 == frm % 10:
                same_col = True
            if s // 10 == frm // 10:
                same_row = True
        name = square_name(frm)
        qualifier = ""
        if others:
            if not same_col:
                qualifier = name[0]
            elif not same_row:
                qualifier = name[1]
            else:
                qualifier = name
        return _SAN[kind] + qualifier + ("x" if capture else "") + dest
