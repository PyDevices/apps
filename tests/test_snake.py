# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Snake's rules, with no screen: moving, turning, eating, and the two ways to crash.

    python -m unittest tests.test_snake
"""

import importlib.util
import os
import unittest

# The rules alone: the package's __init__ draws with LVGL.
_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps", "snake", "game.py")
_spec = importlib.util.spec_from_file_location("snake_game", _PATH)
game = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(game)


def first(n):
    """Food always goes in the first free cell, reading across from the top left."""
    return 0


class Rules(unittest.TestCase):
    def test_starts_in_the_middle_heading_right(self):
        g = game.Game(10, 6, first)
        self.assertEqual(g.body, [(5, 3), (4, 3), (3, 3)])
        self.assertEqual(g.heading, game.RIGHT)
        self.assertEqual(g.food, (0, 0))

    def test_a_step_moves_the_head_and_the_tail(self):
        g = game.Game(10, 6, first)
        self.assertEqual(g.step(), "moved")
        self.assertEqual(g.body, [(6, 3), (5, 3), (4, 3)])

    def test_turning_back_is_ignored(self):
        g = game.Game(10, 6, first)
        g.turn(game.LEFT)
        g.step()
        self.assertEqual(g.heading, game.RIGHT)
        g.turn(game.UP)
        g.step()
        self.assertEqual(g.body[0], (6, 2))

    def test_eating_grows_it_and_moves_the_food(self):
        g = game.Game(10, 6, lambda n: n - 1)  # the last free cell: the bottom right
        self.assertEqual(g.food, (9, 5))
        g.turn(game.DOWN)
        g.step()
        g.step()
        g.turn(game.RIGHT)
        for _ in range(3):
            self.assertEqual(g.step(), "moved")
        self.assertEqual(g.step(), "ate")
        self.assertEqual((g.score, len(g.body)), (1, 4))
        self.assertNotEqual(g.food, (9, 5))
        self.assertNotIn(g.food, g.body)

    def test_a_wall_ends_it(self):
        g = game.Game(10, 6, first)
        for _ in range(4):
            self.assertEqual(g.step(), "moved")
        self.assertEqual(g.step(), "crashed")
        self.assertTrue(g.over)
        self.assertEqual(g.step(), "crashed")

    def test_its_own_body_ends_it(self):
        g = game.Game(10, 6, first)
        g.body = [(5, 3), (4, 3), (4, 2), (5, 2), (6, 2), (6, 3)]
        g.turn(game.UP)
        self.assertEqual(g.step(), "crashed")

    def test_its_tail_moving_away_leaves_room(self):
        g = game.Game(10, 6, first)
        g.body = [(5, 3), (5, 2), (4, 2), (4, 3)]
        g.heading = g._next = game.DOWN
        g.turn(game.LEFT)
        self.assertEqual(g.step(), "moved")

    def test_a_grid_too_small_is_refused(self):
        with self.assertRaises(ValueError):
            game.Game(4, 6)


if __name__ == "__main__":
    unittest.main()
