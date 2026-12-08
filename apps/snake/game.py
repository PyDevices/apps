# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play Snake's rules on a grid, with no screen: what the app draws.

    from apps.snake.game import Game, RIGHT, UP

    game = Game(20, 12)
    game.turn(UP)
    game.step()        # "moved", "ate" or "crashed"
    game.body          # [(col, row), ...], the head first
"""

import random

#: Directions, as a step across and a step down.
UP = (0, -1)
DOWN = (0, 1)
LEFT = (-1, 0)
RIGHT = (1, 0)
#: How long the snake is at the start.
START_LENGTH = 3


class Game:
    """One game on a grid *cols* across and *rows* down.

    The snake starts in the middle heading right. Each `step` moves it one
    cell, and eating the food grows it by one. Running into a wall or into
    itself ends the game.

    Args:
        cols (int): the grid's width in cells, at least 5.
        rows (int): its height in cells, at least 3.
        rand: what picks the food's cell, called as ``rand(n)`` for a
            number from 0 to n - 1; a seeded one makes a game repeat.

    Attributes:
        body (list): the snake's cells, ``(col, row)``, the head first.
        food (tuple): the food's cell, or None once the grid is full.
        score (int): how much it has eaten.
        over (bool): True once it has crashed.
    """

    def __init__(self, cols, rows, rand=None):
        if cols < 5 or rows < 3:
            raise ValueError("a %d x %d grid is too small: 5 x 3 at least" % (cols, rows))
        self.cols = cols
        self.rows = rows
        self._rand = rand or (lambda n: random.getrandbits(16) % n)
        col, row = cols // 2, rows // 2
        self.body = [(col - i, row) for i in range(START_LENGTH)]
        self.heading = RIGHT
        self._next = RIGHT
        self.score = 0
        self.over = False
        self.food = None
        self._place_food()

    def turn(self, direction):
        """Head *direction* from the next step on. Turning straight back is
        ignored: the snake can't reverse into itself."""
        if direction[0] == -self.heading[0] and direction[1] == -self.heading[1]:
            return
        self._next = direction

    def step(self):
        """Move one cell: ``"moved"``, ``"ate"`` (the snake grew and the food
        moved) or ``"crashed"`` (the game is over)."""
        if self.over:
            return "crashed"
        self.heading = self._next
        col, row = self.body[0]
        head = (col + self.heading[0], row + self.heading[1])
        ate = head == self.food
        # The tail moves away as the head moves in, unless the snake grows.
        body = self.body if ate else self.body[:-1]
        if not (0 <= head[0] < self.cols and 0 <= head[1] < self.rows) or head in body:
            self.over = True
            return "crashed"
        self.body = [head] + body
        if ate:
            self.score += 1
            self._place_food()
            return "ate"
        return "moved"

    def _place_food(self):
        free = self.cols * self.rows - len(self.body)
        if free <= 0:
            self.food = None
            return
        n = self._rand(free)
        taken = set(self.body)
        for row in range(self.rows):
            for col in range(self.cols):
                if (col, row) in taken:
                    continue
                if n == 0:
                    self.food = (col, row)
                    return
                n -= 1
