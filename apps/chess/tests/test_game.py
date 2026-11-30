# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The rules the game keeps: special moves, the ends of a game, notation and undo."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from chess import engine, game  # noqa: E402
from chess.engine import square_of as sq  # noqa: E402


def play(g, *ucis):
    for u in ucis:
        m = g.play_uci(u)
        assert m is not None, "%s is not legal in %s" % (u, g.pos.fen())
    return g


class Moves(unittest.TestCase):
    def test_castling_both_sides(self):
        g = game.Game("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        m = g.play_uci("e1g1")
        self.assertEqual(m.san, "O-O")
        self.assertEqual(m.rook, (sq("h1"), sq("f1")))
        m = g.play_uci("e8c8")
        self.assertEqual(m.san, "O-O-O")
        self.assertEqual(g.piece(sq("d8")), engine.ROOK | engine.BLACK)

    def test_no_castling_through_check(self):
        g = game.Game("5r1k/8/8/8/8/8/8/R3K2R w KQ - 0 1")
        self.assertNotIn((sq("e1"), sq("g1")), g.legal())  # through f1
        self.assertIn((sq("e1"), sq("c1")), g.legal())
        g = game.Game("4r2k/8/8/8/8/8/8/R3K2R w KQ - 0 1")
        self.assertNotIn((sq("e1"), sq("g1")), g.legal())  # out of check
        self.assertNotIn((sq("e1"), sq("c1")), g.legal())

    def test_castling_lost_when_the_rook_moves(self):
        g = play(game.Game("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"), "h1h2", "a8a7", "h2h1", "a7a8")
        self.assertNotIn((sq("e1"), sq("g1")), g.legal())
        self.assertIn((sq("e1"), sq("c1")), g.legal())

    def test_en_passant(self):
        g = play(game.Game(), "e2e4", "a7a6", "e4e5", "d7d5")
        m = g.play_uci("e5d6")
        self.assertEqual(m.san, "exd6")
        self.assertEqual(m.captured, sq("d5"))
        self.assertEqual(g.piece(sq("d5")), 0)

    def test_en_passant_only_at_once(self):
        g = play(game.Game(), "e2e4", "a7a6", "e4e5", "d7d5", "h2h3", "h7h6")
        self.assertIsNone(g.play_uci("e5d6"))

    def test_promotion_choice(self):
        for letter, piece in (("q", engine.QUEEN), ("r", engine.ROOK), ("b", engine.BISHOP), ("n", engine.KNIGHT)):
            g = game.Game("8/P6k/8/8/8/8/8/K7 w - - 0 1")
            m = g.play_uci("a7a8" + letter)
            self.assertEqual(g.piece(sq("a8")), piece)
            self.assertEqual(m.uci, "a7a8" + letter)
        g = game.Game("8/P6k/8/8/8/8/8/K7 w - - 0 1")
        self.assertIsNone(g.play_uci("a7a8"))  # a promotion must say what to

    def test_cannot_leave_king_in_check(self):
        g = game.Game("4k3/8/8/8/8/8/4r3/4K2B w - - 0 1")
        self.assertEqual(sorted(g.targets(sq("h1"))), [])
        self.assertIsNone(g.play_uci("h1g2"))


class Endings(unittest.TestCase):
    def test_fools_mate(self):
        g = play(game.Game(), "f2f3", "e7e5", "g2g4", "d8h4")
        self.assertEqual(g.result, ("checkmate", engine.BLACK))
        self.assertEqual(g.last.san, "Qh4#")
        self.assertEqual(g.outcome(), "Checkmate: Black wins")
        self.assertEqual(g.legal(), [])

    def test_stalemate(self):
        g = play(game.Game("7k/8/6Q1/8/8/8/8/K7 w - - 0 1"), "g6f7")
        self.assertEqual(g.result, ("stalemate", None))

    def test_fifty_moves(self):
        g = game.Game("4k3/8/8/8/8/8/8/R3K3 w - - 98 80")
        play(g, "a1a2")
        self.assertIsNone(g.result)
        play(g, "e8e7")
        self.assertEqual(g.result, ("fifty", None))

    def test_repetition(self):
        g = play(game.Game(), "g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1")
        self.assertIsNone(g.result)
        play(g, "f6g8")
        self.assertEqual(g.result, ("repetition", None))

    def test_not_enough_material(self):
        g = play(game.Game("4k3/8/8/8/8/8/3r4/3NK3 w - - 0 1"), "e1d2")
        self.assertEqual(g.result, ("material", None))
        g = play(game.Game("4k3/8/8/8/8/8/3r4/2BNK3 w - - 0 1"), "e1d2")
        self.assertIsNone(g.result)  # bishop and knight can mate

    def test_check_flag(self):
        g = play(game.Game(), "e2e4", "f7f6")
        m = g.play_uci("d1h5")
        self.assertEqual(m.san, "Qh5+")
        self.assertTrue(g.in_check())


class Notation(unittest.TestCase):
    def test_disambiguation(self):
        g = game.Game("4k3/8/8/8/8/8/4K3/R6R w - - 0 1")
        self.assertEqual(g.play_uci("a1d1").san, "Rad1")
        g = game.Game("4k3/R7/8/8/8/8/8/R3K3 w - - 0 1")
        self.assertEqual(g.play_uci("a1a4").san, "R1a4")

    def test_uci_round_trip(self):
        self.assertEqual(game.parse_uci("e7e8n"), (sq("e7"), sq("e8"), engine.KNIGHT))
        self.assertIsNone(game.parse_uci("e9e4"))
        self.assertIsNone(game.parse_uci("e7e8k"))


class Undo(unittest.TestCase):
    def test_undo_restores_everything(self):
        g = play(game.Game(), "e2e4", "d7d5", "e4d5", "g8f6")
        before = g.pos.fen()
        play(g, "f1b5", "c7c6")
        g.undo(2)
        self.assertEqual(g.pos.fen(), before)
        self.assertEqual([m.uci for m in g.moves], ["e2e4", "d7d5", "e4d5", "g8f6"])

    def test_undo_after_mate(self):
        g = play(game.Game(), "f2f3", "e7e5", "g2g4", "d8h4")
        g.undo()
        self.assertIsNone(g.result)
        self.assertTrue(g.legal())

    def test_undo_keeps_repetition_counts(self):
        g = play(game.Game(), "g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1", "f6g8")
        g.undo()
        self.assertIsNone(g.result)
        play(g, "f6g8")
        self.assertEqual(g.result, ("repetition", None))


if __name__ == "__main__":
    unittest.main()
