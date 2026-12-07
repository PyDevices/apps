# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The engine's move generator against known perft counts, and its levels."""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from chess import engine, game  # noqa: E402

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"

# Positions and counts from the Chess Programming Wiki's "Perft Results".
# Between them they cover castling through and out of check, en passant
# (with the pin along a rank in the third), promotion to each piece, and
# checks from every kind of piece.
PERFT = (
    (engine.START, (20, 400, 8902, 197281)),
    (KIWIPETE, (48, 2039, 97862)),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", (14, 191, 2812, 43238)),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", (6, 264, 9467)),
    ("r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1", (6, 264, 9467)),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", (44, 1486, 62379)),
    ("r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", (46, 2079, 89890)),
)


class Perft(unittest.TestCase):
    def test_counts(self):
        for fen, counts in PERFT:
            pos = engine.Position(fen)
            for depth, want in enumerate(counts, 1):
                with self.subTest(fen=fen, depth=depth):
                    self.assertEqual(engine.perft(pos, depth), want)
            # Making and taking back every move leaves the position as it was.
            self.assertEqual(pos.fen(), engine.Position(fen).fen())

    def test_fen_round_trip(self):
        for fen, _ in PERFT:
            self.assertEqual(engine.Position(fen).fen(), fen)


def _material(pos, colour):
    return sum(engine.VALUES[a & 14] for a, _ in pos.pieces[colour] if (a & 14) != engine.KING)


def _match(white, black, seed, plies=60):
    """Play level *white* against level *black*; return the game."""
    g = game.Game()
    g.pos.seed(seed)
    while g.result is None and len(g.moves) < plies:
        level = white if g.turn == engine.WHITE else black
        frm, to, promo = g.think(level)
        g.play(frm, to, promo or engine.QUEEN)
    return g


class Levels(unittest.TestCase):
    def test_mate_in_one(self):
        # Every level from Casual up finds a back-rank mate.
        for level in range(2, len(game.LEVELS)):
            g = game.Game("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
            frm, to, _ = g.think(level)
            g.play(frm, to)
            self.assertEqual(g.result, ("checkmate", engine.WHITE), game.LEVELS[level][0])

    def test_takes_a_hanging_queen(self):
        for level in range(2, len(game.LEVELS)):
            g = game.Game("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
            frm, to, _ = g.think(level)
            self.assertEqual(engine.square_name(to), "d5", game.LEVELS[level][0])

    def test_only_legal_moves(self):
        # In check with a free queen on offer, the engine must still answer the check.
        g = game.Game("4k3/8/8/8/8/2q5/8/r3K2Q w - - 0 1")
        for level in range(len(game.LEVELS)):
            frm, to, _ = g.think(level)
            self.assertIn((frm, to), g.legal())

    def test_club_beats_beginner(self):
        # Club ends up well ahead of Beginner, with either colour. (Strong
        # is Club given more time, so it's left out to keep this quick.)
        top = 3
        g = _match(top, 0, seed=7)
        if g.result is None:
            self.assertGreater(_material(g.pos, engine.WHITE) - _material(g.pos, engine.BLACK), 100)
        else:
            self.assertEqual(g.result, ("checkmate", engine.WHITE))
        g = _match(0, top, seed=11)
        if g.result is None:
            self.assertGreater(_material(g.pos, engine.BLACK) - _material(g.pos, engine.WHITE), 100)
        else:
            self.assertEqual(g.result, ("checkmate", engine.BLACK))

    def test_beginner_blunders(self):
        # Beginner's noise is worth more than a minor piece: over twenty
        # tries it leaves a knight en prise at least once.
        missed = 0
        for seed in range(20):
            g = game.Game("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1")
            g.pos.seed(seed)
            frm, to, _ = g.think(0)
            missed += engine.square_name(to) != "d5"
        self.assertGreater(missed, 0)

    def test_top_level_keeps_to_its_time(self):
        name, _depth, ms, _noise = game.LEVELS[-1]
        g = game.Game(KIWIPETE)
        start = time.monotonic()
        g.think(len(game.LEVELS) - 1)
        self.assertLess((time.monotonic() - start) * 1000, ms * 1.5, name)

    def test_halt(self):
        import _thread

        g = game.Game(KIWIPETE)
        out = []
        _thread.start_new_thread(lambda: out.append(g.pos.think(12)), ())
        time.sleep(0.3)
        g.halt()
        for _ in range(100):
            if out:
                break
            time.sleep(0.05)
        self.assertTrue(out and out[0] is not None)
        self.assertEqual(g.pos.fen(), KIWIPETE)


if __name__ == "__main__":
    unittest.main()
