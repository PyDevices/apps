# SPDX-FileCopyrightText: 2004-2020 Douglas Bagnall and the p4wn contributors
# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Chess's engine: p4wn, a small chess engine, ported from JavaScript.

The original's header, kept as it was::

    /* p4wn, AKA 5k chess - by Douglas Bagnall <douglas@paradise.net.nz>
     *
     * This code is in the public domain, or as close to it as various
     * laws allow. No warranty; no restrictions.
     *
     * lives at http://p4wn.sf.net/
     */

This follows p4wn's src/engine.js (github.com/douglasbagnall/p4wn, commit
fcdda9f): the 10 x 12 board, its piece numbers, the move scoring that
`prepare` sets up before each search, and the alpha-beta tree climber. What
is new here: a search stops at a deadline and deepens one ply at a time
(`Position.think`), it only ever plays a legal move, a level can add noise
so a beginner can win, and `perft` counts positions for the tests. Rules
the search doesn't need (draws, notation) are in `game`.

A square is ``row * 10 + column``: a1 is 21, h1 is 28, a8 is 91 and h8 is
98. Rows 0, 1, 10 and 11 and columns 0 and 9 are the edge.
"""

import math

try:
    from time import ticks_diff, ticks_ms
except ImportError:
    import time

    def ticks_ms():
        return int(time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b


# The pieces are stored as numbers between 2 and 13, inclusive. Empty
# squares are 0, and off-board squares 16. There is some bitwise logic to it:
#  piece & 1 -> colour (white: 0, black: 1)
#  piece & 2 -> single move piece (including pawn)
#  if (piece & 2) == 0:
#     piece & 4  -> row and column moves
#     piece & 8  -> diagonal moves
PAWN = 2
ROOK = 4
KNIGHT = 6
BISHOP = 8
KING = 10
QUEEN = 12
EDGE = 16

WHITE = 0
BLACK = 1

_ORTHO = (1, 10, -1, -10)
_DIAG = (11, 9, -11, -9)
_ALL = (1, 10, 11, 9, -1, -10, -11, -9)
#: The steps each piece takes, by piece number (even ones only).
MOVES = ((), (), (), (), _ORTHO, (), (21, 19, 12, 8, -21, -19, -12, -8), (),
         _DIAG, (), _ALL, (), _ALL, ())

# The relative value of the pieces: the 1, 3, 3, 5, 9 you learn as a kid,
# times 20 for sub-pawn resolution, with bishops a wee boost over knights.
VALUES = (0, 0, 20, 20, 100, 100, 60, 60, 61, 61, 8000, 8000, 180, 180, 0)

# A score over WIN means a king has been taken. It is less than a king's
# value, in case someone sacrifices two queens to mate.
KING_VALUE = VALUES[10]
WIN = KING_VALUE >> 1
WIN_DECAY = 300  # each move, a winning score decreases by this much
WIN_NOW = KING_VALUE - 250
MAX_SCORE = 9999
MIN_SCORE = -MAX_SCORE

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

PIECE_LUT = {"P": 2, "p": 3, "R": 4, "r": 5, "N": 6, "n": 7, "B": 8, "b": 9,
             "K": 10, "k": 11, "Q": 12, "q": 13}
FEN_LUT = "  PpRrNnBbKkQq"

# Weights that never change, set up once.
_CENTRALISING = [0] * 120
_KNIGHT_W = [0] * 120
_BASE_PAWN = [0] * 120
_EDGE_BOARD = bytearray(120)
for _i in range(120):
    _y = _i // 10
    _x = _i % 10
    _dx = abs(_x - 4.5)
    _dy = abs(_y - 5.5)
    _CENTRALISING[_i] = int(6 - math.pow((_dx * _dx + _dy * _dy) * 1.5, 0.6))
    # Knights have a flat topped centre (bishops too, but less so).
    _KNIGHT_W[_i] = int((_dx < 2) + (_dy < 2) * 1.5 + (_dx < 3) + (_dy < 3)) - 2
    _BASE_PAWN[_i] = int("000012347000"[_y])
    if _y > 9 or _y < 2 or _x < 1 or _x > 8:
        _EDGE_BOARD[_i] = EDGE


class Stopped(Exception):
    """A search ran past its deadline or was told to stop."""


def square_name(p):
    """``"e4"`` for square 55."""
    return "abcdefgh"[p % 10 - 1] + str(p // 10 - 1)


def square_of(name):
    """Square 55 for ``"e4"``; None for anything else."""
    if len(name) != 2:
        return None
    x = "abcdefgh".find(name[0]) + 1
    y = "12345678".find(name[1]) + 2
    if x < 1 or y < 2:
        return None
    return y * 10 + x


class Position:
    """A board, whose turn it is, and what p4wn needs to search it."""

    def __init__(self, fen=START, seed=None):
        if fen is None:
            return  # a blank for `copy` to fill
        self.board = bytearray(_EDGE_BOARD)
        self.weights = [[0] * 120 for _ in range(14)]
        self.pieces = [[], []]
        self.values = [list(VALUES), list(VALUES)]
        self.stalemate_scores = [0, 0]
        self.best_pieces = [0, 0]
        self.current_repetitions = 1
        self.nodes = 0
        self.stop = False
        self._deadline = None
        self._search = None
        self._rng = [0, 0, 0, 0]
        self.seed(ticks_ms() if seed is None else seed)
        self.set_fen(fen)

    # --- p4_random_seed, p4_random31, p4_random_int -------------------------

    def seed(self, seed):
        """Start the random numbers (early pawn weights, a level's noise) from *seed*."""
        seed &= 0xFFFFFFFF
        self._rng = [0xF1EA5EED, seed, seed, seed]
        for _ in range(20):
            self.random31()

    def random31(self):
        # Bob Jenkins' small PRNG (burtleburtle.net/bob/rand/smallprng.html).
        r = self._rng
        m = 0xFFFFFFFF
        b = r[1]
        c = r[2]
        e = (r[0] - (((b << 27) | (b >> 5)) & m)) & m
        r[0] = b ^ (((c << 17) | (c >> 15)) & m)
        r[1] = (c + r[3]) & m
        r[2] = (r[3] + e) & m
        r[3] = (e + r[0]) & m
        return r[3] & 0x7FFFFFFF

    def random_int(self, top):
        """A uniform integer in ``[0, top)``."""
        top = int(top)
        if top <= 1:
            return 0
        mask = top - 1
        mask |= mask >> 1
        mask |= mask >> 2
        mask |= mask >> 4
        mask |= mask >> 8
        mask |= mask >> 16
        while True:
            r = self.random31() & mask
            if r < top:
                return r

    # --- FEN ---------------------------------------------------------------

    def set_fen(self, fen):
        """Set the position from a FEN string."""
        bits = fen.split()
        board = self.board
        y = 90
        x = 1
        for c in bits[0]:
            if c == "/":
                x = 1
                y -= 10
                if y < 20:
                    break
                continue
            piece = PIECE_LUT.get(c)
            if piece and x < 9:
                board[y + x] = piece
                x += 1
            elif "1" <= c <= "8":
                end = min(x + int(c), 9)
                while x < end:
                    board[y + x] = 0
                    x += 1
        self.to_play = BLACK if len(bits) > 1 and bits[1].lower() == "b" else WHITE
        castles = bits[2] if len(bits) > 2 else "-"
        self.castles = 0
        # A FEN may claim a castle its pieces aren't in place for.
        wk = board[25] == KING
        bk = board[95] == KING + 1
        lut = {"k": 8 * (bk and board[98] == ROOK + 1), "q": 4 * (bk and board[91] == ROOK + 1),
               "K": 2 * (wk and board[28] == ROOK), "Q": 1 * (wk and board[21] == ROOK)}
        for c in castles:
            self.castles |= lut.get(c, 0)
        ep = bits[3] if len(bits) > 3 else "-"
        self.enpassant = square_of(ep) or 0 if ep != "-" else 0
        self.draw_timeout = int(bits[4]) if len(bits) > 4 else 0
        moveno = int(bits[5]) if len(bits) > 5 else 1
        self.moveno = 2 * (moveno - 1) + self.to_play
        self.prepared = False
        self._find_pieces()

    def fen(self, reduced=False):
        """The position as FEN; *reduced* leaves off the two counters."""
        board = self.board
        rows = []
        for y in range(9, 1, -1):
            row = ""
            count = 0
            for x in range(1, 9):
                piece = board[y * 10 + x]
                if piece == 0:
                    count += 1
                else:
                    if count:
                        row += str(count)
                    row += FEN_LUT[piece]
                    count = 0
            if count:
                row += str(count)
            rows.append(row)
        out = "/".join(rows) + " " + "wb"[self.to_play] + " "
        castles = ""
        for bit, c in ((2, "K"), (1, "Q"), (8, "k"), (4, "q")):
            if self.castles & bit:
                castles += c
        out += (castles or "-") + " " + (square_name(self.enpassant) if self.enpassant else "-")
        if reduced:
            return out
        return out + " %d %d" % (self.draw_timeout, (self.moveno >> 1) + 1)

    def copy(self):
        """Another position like this one, for a search to play with."""
        p = Position(None)
        p.board = bytearray(self.board)
        p.weights = [[0] * 120 for _ in range(14)]
        p.pieces = [list(self.pieces[0]), list(self.pieces[1])]
        p.values = [list(VALUES), list(VALUES)]
        p.stalemate_scores = [0, 0]
        p.best_pieces = [0, 0]
        p.current_repetitions = self.current_repetitions
        p.nodes = 0
        p.stop = False
        p._deadline = None
        p._search = None
        p._rng = list(self._rng)
        p.to_play = self.to_play
        p.castles = self.castles
        p.enpassant = self.enpassant
        p.draw_timeout = self.draw_timeout
        p.moveno = self.moveno
        p.prepared = False
        return p

    def _find_pieces(self):
        board = self.board
        pieces = [[], []]
        for i in range(20, 100):
            a = board[i]
            if a and a != EDGE:
                pieces[a & 1].append((a, i))
        self.pieces = pieces

    # --- p4_prepare --------------------------------------------------------

    def prepare(self):
        """Work out the weights for scoring moves in this position.

        Called before each search, not each move, so it may be slowish; it
        drifts out of step with the board in a deep search, which is fine:
        heuristics are heuristics.
        """
        board = self.board
        self._find_pieces()
        moveno = self.moveno >> 1
        # High earliness_weight means a low move number.
        earliness_weight = 0 if moveno > 50 else int(6 * math.exp(moveno * -0.07))
        king_should_hide = moveno < 12
        early = moveno < 5
        kings = [0, 0]
        material = [0, 0]
        best_pieces = [0, 0]
        for colour in (0, 1):
            for a, i in self.pieces[colour]:
                piece = a & 14
                if piece == KING:
                    kings[colour] = i
                else:
                    material[colour] += VALUES[piece]
                    best_pieces[colour] = max(best_pieces[colour], VALUES[piece])

        # Does a draw seem likely soon?
        draw_likely = self.draw_timeout > 90 or self.current_repetitions >= 2
        qvalue = VALUES[QUEEN]  # ballast in various ratios
        material_sum = material[0] + material[1] + 2 * qvalue
        wmul = 2 * (material[1] + qvalue) / material_sum
        bmul = 2 * (material[0] + qvalue) / material_sum
        multipliers = (wmul, bmul)
        emptiness = 4 * QUEEN / material_sum
        self.stalemate_scores = [int(0.5 + (wmul - 1) * 2 * qvalue), int(0.5 + (bmul - 1) * 2 * qvalue)]
        values = [[], []]
        for v in VALUES:
            if v < WIN:  # not a king
                values[0].append(int(v * wmul + 0.5))
                values[1].append(int(v * bmul + 0.5))
            else:
                values[0].append(v)
                values[1].append(v)
        self.values = values
        # Used for pruning quiescence search.
        self.best_pieces = [int(best_pieces[0] * wmul + 0.5), int(best_pieces[1] * bmul + 0.5)]

        kx = (kings[0] % 10, kings[1] % 10)
        ky = (kings[0] // 10, kings[1] // 10)

        # The frontmost pawns in each file.
        pawn_cols = [{}, {}]
        for y in range(3, 9):
            for x in range(1, 9):
                a = board[y * 10 + x]
                if (a & 14) != PAWN:
                    continue
                if (a & 1) == 0:
                    pawn_cols[0][x] = y
                elif x not in pawn_cols[1]:
                    pawn_cols[1][x] = y
        target_king = moveno >= 20 or material_sum < 5 * qvalue
        weights = self.weights

        for y in range(2, 10):
            for x in range(1, 9):
                i = y * 10 + x
                early_centre = _CENTRALISING[i] * earliness_weight
                plateau = _KNIGHT_W[i]
                for c in (0, 1):
                    dx = abs(kx[1 - c] - x)
                    dy = abs(ky[1 - c] - y)
                    our_dx = abs(kx[c] - x)
                    d = max(math.sqrt(dx * dx + dy * dy), 1) + 1
                    mul = multipliers[c]  # (mul < 1) <==> we're winning
                    mul3 = mul * mul * mul
                    at_home = y == 2 + c * 7
                    pawn_home = y == 3 + c * 5
                    row4 = y == 5 + c
                    promotion_row = y == 9 - c * 7
                    get_out = (early and at_home) * -5

                    knight = int(early_centre * 0.3) + 2 * plateau + get_out
                    rook = int(early_centre * 0.3)
                    bishop = int(early_centre * 0.6) + plateau + get_out
                    if at_home:
                        rook += (x == 4 or x == 5) * (earliness_weight + (not target_king))
                        rook += (x == 1 or x == 8) * (10 < moveno < 20) * -3
                        rook += (x == 2 or x == 7) * (10 < moveno < 20) * -1

                    # The queen stays home early, then jumps right in; kings
                    # stay back on the home row for a while.
                    queen = int(plateau * 0.5 + early_centre * (0.5 - early))
                    king = (king_should_hide and at_home) * 2 * earliness_weight

                    # An empty board makes pawn advancement more urgent.
                    get_on_with_it = max(emptiness * 2, 1)
                    pawn = get_on_with_it * _BASE_PAWN[119 - i if c else i]
                    if early:
                        # Early pawn weights are slightly randomised, so each game is different.
                        if 4 <= y <= 7:
                            boost = 1 + 3 * (y == 5 or y == 6)
                            pawn += int((boost + self.random_int(4)) * 0.1 * early_centre)
                        if x == 4 or x == 5:
                            # Discourage middle pawns from waiting at home.
                            pawn -= 3 * pawn_home
                            pawn += 3 * row4
                    # The promotion row is weighted as a queen minus a pawn.
                    if promotion_row:
                        pawn += values[c][QUEEN] - values[c][PAWN]
                    # Pawns in front of a castled king should stay there.
                    pawn += 4 * (y == 3 and ky[c] == 2 and our_dx < 2 and kx[c] != 5 and x != 4 and x != 5)
                    # Passed pawns (no opposing pawn in front) are encouraged.
                    cols = pawn_cols[1 - c]
                    if x not in cols or (c == 0 and cols[x] < y) or (c == 1 and cols[x] > y):
                        pawn += 2

                    # After a while, go for the opposite king: attract pieces
                    # into its area to mill about, waiting for a chance.
                    if target_king:
                        knight += 2 * int(8 * mul / d)
                        rook += 2 * ((dx < 2) + (dy < 2))
                        bishop += 3 * (abs(dx - dy) < 2)
                        queen += 2 * int(8 / d) + (dx * dy == 0) + (dx - dy == 0)
                        # The losing king keeps to the middle, while the
                        # winning king goes in for the kill.
                        king_centre_wt = 8 * emptiness * _CENTRALISING[i]
                        king += int(150 * emptiness / (mul3 * d) + king_centre_wt * mul3)
                    weights[PAWN + c][i] = int(pawn)
                    weights[KNIGHT + c][i] = knight
                    weights[ROOK + c][i] = rook
                    weights[BISHOP + c][i] = bishop
                    weights[QUEEN + c][i] = queen
                    weights[KING + c][i] = king

                    if draw_likely and mul < 1:
                        # The winning side wants to avoid a draw, so it adds
                        # jitter to its weights.
                        top = 3 / mul3
                        for j in range(2 + c, 14, 2):
                            weights[j][i] += self.random_int(top)
        self.prepared = True

    # --- p4_parse ----------------------------------------------------------

    def parse(self, colour, ep, score):
        """Every pseudo-legal move for *colour*, as ``(score, from, to)``,
        captures first. Castling is checked for passing through check."""
        board = self.board
        other_colour = 1 - colour
        direction = 10 - 20 * colour
        movelist = []
        captures = []
        push = movelist.append
        take = captures.append
        castle_flags = (self.castles >> (colour * 2)) & 3
        values = self.values[other_colour]
        all_weights = self.weights
        pieces = self.pieces[colour]
        for j in range(len(pieces) - 1, -1, -1):
            s = pieces[j][1]
            a = board[s]
            weight_lut = all_weights[a]
            weight = score - weight_lut[s]
            a &= 14
            if a > 2:  # not a pawn
                moves = MOVES[a]
                if a & 2:  # knight and king: single steps
                    for m in moves:
                        e = s + m
                        E = board[e]
                        if not E:
                            push((weight + weight_lut[e], s, e))
                        elif (E & 17) == other_colour:
                            take((weight + values[E] + weight_lut[e] + all_weights[E][e], s, e))
                    if a == KING and castle_flags:
                        if ((castle_flags & 1) and board[s - 1] + board[s - 2] + board[s - 3] == 0
                                and check_castling(board, s - 2, other_colour, direction, -1)):
                            push((weight + 12, s, s - 2))  # queen side: encouragement, no analysis
                        if ((castle_flags & 2) and board[s + 1] + board[s + 2] == 0
                                and check_castling(board, s, other_colour, direction, 1)):
                            push((weight + 13, s, s + 2))
                else:  # rook, bishop, queen: slides
                    for m in moves:
                        e = s
                        while True:
                            e += m
                            E = board[e]
                            if not E:
                                push((weight + weight_lut[e], s, e))
                                continue
                            if (E & 17) == other_colour:
                                take((weight + values[E] + weight_lut[e] + all_weights[E][e], s, e))
                            break
            else:  # pawns
                e = s + direction
                if not board[e]:
                    push((weight + weight_lut[e], s, e))
                    # s * (120 - s) < 3200 is true for the outer two rows on either side.
                    e2 = e + direction
                    if s * (120 - s) < 3200 and not board[e2]:
                        push((weight + weight_lut[e2], s, e2))
                e -= 1
                E = board[e]
                if E and (E & 17) == other_colour:
                    take((weight + values[E] + weight_lut[e] + all_weights[E][e], s, e))
                e += 2
                E = board[e]
                if E and (E & 17) == other_colour:
                    take((weight + values[E] + weight_lut[e] + all_weights[E][e], s, e))
        if ep:
            pawn = PAWN | colour
            weight_lut = all_weights[pawn]
            s = ep - direction - 1
            taken = values[PAWN] + all_weights[PAWN | other_colour][ep - direction]
            if board[s] == pawn:
                take((score - weight_lut[s] + weight_lut[ep] + taken, s, ep))
            s += 2
            if board[s] == pawn:
                take((score - weight_lut[s] + weight_lut[ep] + taken, s, ep))
        captures.extend(movelist)
        return captures

    # --- p4_check_check ----------------------------------------------------

    def in_check(self, colour):
        """True when *colour*'s king is attacked."""
        board = self.board
        s = 0
        king = KING | colour
        pieces = self.pieces[colour]
        # The pieces list updates from the end, so the last king is right.
        for i in range(len(pieces) - 1, -1, -1):
            if pieces[i][0] == king:
                s = pieces[i][1]
                break
        other_colour = 1 - colour
        direction = 10 - 20 * colour
        pawn = PAWN | other_colour
        if board[s + direction - 1] == pawn or board[s + direction + 1] == pawn:
            return True
        knight = KNIGHT | other_colour
        king = KING | other_colour
        knight_moves = MOVES[KNIGHT]
        for i in range(8):
            if board[s + knight_moves[i]] == knight or board[s + _ALL[i]] == king:
                return True
        # diag_mask ignores the rook moves of queens, grid_mask the bishop moves.
        diag_slider = BISHOP | other_colour
        grid_slider = ROOK | other_colour
        for i in range(4):
            m = _DIAG[i]
            e = s + m
            E = board[e]
            while not E:
                e += m
                E = board[e]
            if (E & 27) == diag_slider:
                return True
            m = _ORTHO[i]
            e = s + m
            E = board[e]
            while not E:
                e += m
                E = board[e]
            if (E & 23) == grid_slider:
                return True
        return False

    # --- p4_make_move, p4_unmake_move ----------------------------------------

    def make(self, s, e, promotion=QUEEN):
        """Play the move; return what `unmake` needs to take it back."""
        board = self.board
        S = board[s]
        E = board[e]
        board[e] = S
        board[s] = 0
        piece = S & 14
        moved_colour = S & 1
        end_piece = S  # differs from S when a pawn promotes
        rs = re = rook = 0
        ep_taken = ep_position = 0
        ep = 0
        if piece == PAWN:
            if (60 - e) * (60 - e) > 900:
                # Got to the end: replace the pawn on the board and in the pieces list.
                end_piece = (promotion & 14) | moved_colour
                board[e] = end_piece
            elif ((s ^ e) & 1) and E == 0:
                # A diagonal move to an empty square: en passant.
                ep_position = e - 10 + 20 * moved_colour
                ep_taken = board[ep_position]
                board[ep_position] = 0
            elif (s - e) * (s - e) == 400:
                # Two rows at the start.
                ep = (s + e) >> 1
        elif piece == KING and (s - e) * (s - e) == 4:
            # Castling: move the rook too.
            rs = s - 4 + (s < e) * 7
            re = (s + e) >> 1
            rook = moved_colour + ROOK
            board[rs] = 0
            board[re] = rook

        old_castles = self.castles
        if old_castles:
            mask = 0
            shift = moved_colour * 2
            side = moved_colour * 70
            s2 = s - side
            e2 = e + side
            # Wipe both our sides if the king moves, one from a rook's corner,
            if s2 == 25:
                mask |= 3 << shift
            elif s2 == 21:
                mask |= 1 << shift
            elif s2 == 28:
                mask |= 2 << shift
            # or the other side's on any move to its corners.
            if e2 == 91:
                mask |= 4 >> shift
            elif e2 == 98:
                mask |= 8 >> shift
            self.castles = old_castles & ~mask

        old_pieces = self.pieces
        ours = [x for x in old_pieces[moved_colour] if x[1] != s and x[1] != rs]
        ours.append((end_piece, e))
        if rook:
            ours.append((rook, re))
        if E or ep_taken:
            gone = ep_position if ep_taken else e
            theirs = [x for x in old_pieces[1 - moved_colour] if x[1] != gone]
        else:
            theirs = old_pieces[1 - moved_colour]
        self.pieces = [ours, theirs] if moved_colour == 0 else [theirs, ours]
        return (s, e, S, E, ep, old_castles, rs, re, rook, ep_position, ep_taken, old_pieces)

    def unmake(self, move):
        """Take back a move `make` played."""
        s, e, S, E, ep, castles, rs, re, rook, ep_position, ep_taken, pieces = move
        board = self.board
        if ep_position:
            board[ep_position] = ep_taken
        board[s] = S
        board[e] = E
        if rs:
            board[rs] = rook
            board[re] = 0
        self.pieces = pieces
        self.castles = castles

    # --- p4_optimise_piece_list ----------------------------------------------

    def optimise_piece_list(self):
        """Order each side's pieces so the likeliest good moves come first."""
        movelists = (self.parse(0, 0, 0), self.parse(1, 0, 0))
        board = self.board
        for colour in (0, 1):
            our_values = self.values[colour]
            pieces = self.pieces[colour]
            movelist = movelists[colour]
            threats = movelists[1 - colour]
            scores = {}
            for piece, pos in pieces:
                scores[pos] = [0, piece, pos, 0]
            # The best score for each piece by pure static weights, ignoring
            # captures, which have their own path to the top.
            for score, s, e in movelist:
                if not board[e]:
                    x = scores[s]
                    if score > x[0]:
                        x[0] = score
            # Moving out of a threat is worth considering. (p4wn meant to
            # weigh a pawn's threat more, but its test is always true.)
            for _score, s, e in threats:
                x = scores.get(e)
                if x is not None and x[3] < 0.01:
                    x[3] = 0.01
            ordered = []
            for i in range(20, 100):
                x = scores.get(i)
                if x is not None:
                    x[0] += x[3] * our_values[x[1]]
                    ordered.append(x)
            # MicroPython's sort isn't stable: the square breaks ties, so
            # every interpreter searches in the same order.
            ordered.sort(key=lambda x: (x[0], x[2]))
            self.pieces[colour] = [(x[1], x[2]) for x in ordered]

    # --- p4_alphabeta_treeclimber ----------------------------------------------

    def _climb(self, count, colour, score, s, e, alpha, beta):
        self.nodes += 1
        if not (self.nodes & 63) and (self.stop or (self._deadline is not None and ticks_diff(ticks_ms(), self._deadline) > 0)):
            raise Stopped()
        move = self.make(s, e, QUEEN)
        movelist = self.parse(colour, move[4], -score)
        if count:
            # Branch nodes.
            ncolour = 1 - colour
            climb = self._climb
            for mscore, ms, me in movelist:
                if mscore > WIN:  # we won! Don't look further.
                    alpha = KING_VALUE
                    break
                t = -climb(count - 1, ncolour, mscore, ms, me, -beta, -alpha)
                if t > alpha:
                    alpha = t
                if alpha >= beta:
                    break
            if alpha < -WIN_NOW and not self.in_check(colour):
                # Whatever we do, we lose the king; but not being in check,
                # this is stalemate, and the score doesn't apply.
                alpha = self.stalemate_scores[colour]
            if alpha < -WIN:
                # Make a distant mate seem less bad.
                alpha += WIN_DECAY
        else:
            # Leaf nodes.
            for mv in movelist:
                if mv[0] > alpha:
                    alpha = mv[0]
                    if alpha >= beta:
                        break
        self.unmake(move)
        return alpha

    # --- p4_findmove, with a deadline and deepening ------------------------------

    def legal_moves(self, colour=None):
        """``[(score, from, to), ...]``: the pseudo-legal moves that don't
        leave the mover's king attacked. One move per promotion."""
        if colour is None:
            colour = self.to_play
        out = []
        for mv in self.parse(colour, self.enpassant, 0):
            undo = self.make(mv[1], mv[2], QUEEN)
            if not self.in_check(colour):
                out.append(mv)
            self.unmake(undo)
        return out

    def think(self, depth, ms=None, noise=0, progress=None):
        """The move p4wn picks, as ``(from, to, score, depth_reached)``.

        It searches one ply deeper at a time, up to *depth* (0 scores each
        move by its weights alone), and stops at *ms* milliseconds, keeping
        the best move of the deepest search that finished; the first always
        finishes. *noise* adds up to that many points (a pawn is about 20)
        at random to each move's score, so a low level misses things.
        *progress(depth, from, to, score)* is called after each depth.
        Returns None when there is no legal move.

        The search runs on a copy, so this position is never touched, and
        `halt` from another thread ends it early.
        """
        p = self.copy()
        self._search = p
        try:
            return p._think(depth, ms, noise, progress)
        finally:
            self.nodes = p.nodes
            self._search = None

    def halt(self):
        """End a `think` running on another thread; it returns what it has."""
        p = getattr(self, "_search", None)
        if p is not None:
            p.stop = True

    def _think(self, depth, ms, noise, progress):
        self.prepare()
        self.optimise_piece_list()
        colour = self.to_play
        self.nodes = 0
        roots = self.legal_moves(colour)
        if not roots:
            return None

        def jitter():
            return self.random_int(2 * noise + 1) - noise if noise else 0

        if depth <= 0:
            best = None
            for mv in roots:
                v = mv[0] + jitter()
                if best is None or v > best[2]:
                    best = (mv[1], mv[2], v, 0)
            return best

        start = ticks_ms()
        result = None
        order = roots
        for d in range(1, depth + 1):
            # The first depth always finishes; later ones stop at the deadline.
            self._deadline = None if (d == 1 or ms is None) else start + ms
            scored = []
            alpha = MIN_SCORE
            try:
                for mv in order:
                    if noise:
                        # Every move gets a true score, so the noise picks
                        # among real alternatives.
                        t = -self._climb(d - 1, 1 - colour, mv[0], mv[1], mv[2], MIN_SCORE, MAX_SCORE) + jitter()
                    else:
                        t = -self._climb(d - 1, 1 - colour, mv[0], mv[1], mv[2], MIN_SCORE, -alpha)
                    scored.append((t, mv))
                    if t > alpha:
                        alpha = t
            except Stopped:
                break  # the board is mid-move, but it's a copy
            # Of equal scores, the move searched first stays first.
            ranked = sorted(range(len(scored)), key=lambda i: (-scored[i][0], i))
            best_t, best_mv = scored[ranked[0]]
            result = (best_mv[1], best_mv[2], best_t, d)
            order = [scored[i][1] for i in ranked]
            if progress is not None:
                progress(d, best_mv[1], best_mv[2], best_t)
            if best_t > WIN or self.stop:
                break  # a mate needs no deeper look
            if ms is not None and ticks_diff(ticks_ms(), start) * 4 > ms:
                # The next depth takes several times as long: it wouldn't finish.
                break
        self._deadline = None
        return result


def check_castling(board, s, colour, direction, side):
    """True when *colour* attacks none of the three squares from *s*
    rightwards, so a king may castle across them.

    *s* is the king's square, or its destination for the queen's side;
    *direction* is the castling side's forward step; *side* is -1 for the
    queen's side and 1 for the king's.
    """
    knight = colour + KNIGHT
    diag_slider = BISHOP | colour
    grid_slider = ROOK | colour
    king_pawn = 2 | colour
    # The three squares, checked for sliders and near knights.
    for p in range(s, s + 3):
        e = p + direction
        E = board[e]
        while not E:
            e += direction
            E = board[e]
        if (E & 23) == grid_slider:
            return False
        delta = direction - 1
        e = p + delta
        E = board[e]
        while not E:
            e += delta
            E = board[e]
        if (E & 27) == diag_slider:
            return False
        delta += 2
        e = p + delta
        E = board[e]
        while not E:
            e += delta
            E = board[e]
        if (E & 27) == diag_slider:
            return False
        # Knights on the next row (the row after is below).
        if board[p + direction - 2] == knight or board[p + direction + 2] == knight:
            return False
    # A pawn or king in any of five squares on the next row, or a knight on the one after.
    for p in range(s + direction - 1, s + direction + 4):
        if (board[p] & 23) == king_pawn or board[p + direction] == knight:
            return False
    # Rooks and queens along the back row, on the far side. The near side
    # can't attack: the castling rook is there.
    e = s + 2 if side < 0 else s
    e -= side
    E = board[e]
    while not E:
        e -= side
        E = board[e]
    if (E & 23) == grid_slider:
        return False
    return True


def insufficient_material(board):
    """True when neither side has the pieces to mate: kings with at most one
    knight, or bishops all on one colour of square."""
    knights = False
    bishops = None
    for i in range(20, 100):
        piece = board[i] & 14
        if piece == 0 or piece == KING or board[i] == EDGE:
            continue
        if piece == KNIGHT:
            # Only one knight of either colour, never with a bishop.
            if knights or bishops is not None:
                return False
            knights = True
        elif piece == BISHOP:
            # Any number of bishops, on only one colour of square.
            parity = (i & 1) ^ ((i // 10) & 1)
            if knights:
                return False
            if bishops is None:
                bishops = parity
            elif bishops != parity:
                return False
        else:
            return False
    return True


def perft(pos, depth):
    """How many positions *depth* plies from *pos*, every legal move and
    each of a promotion's four pieces counted: the standard test of a move
    generator."""
    if depth == 0:
        return 1
    colour = pos.to_play
    total = 0
    for _score, s, e in pos.parse(colour, pos.enpassant, 0):
        promo = (pos.board[s] & 14) == PAWN and (e > 90 or e < 30)
        for piece in ((QUEEN, ROOK, BISHOP, KNIGHT) if promo else (QUEEN,)):
            undo = pos.make(s, e, piece)
            if not pos.in_check(colour):
                if depth == 1:
                    total += 1
                else:
                    saved = (pos.to_play, pos.enpassant)
                    pos.to_play = 1 - colour
                    pos.enpassant = undo[4]
                    total += perft(pos, depth - 1)
                    pos.to_play, pos.enpassant = saved
            pos.unmake(undo)
    return total
