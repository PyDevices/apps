# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Snake: steer a snake to the food, and don't run into the walls or yourself.

Steer with the arrow keys, from a keyboard, a gamepad's d-pad or a knob's
keys, or by swiping on a touch screen. Enter or a tap starts a game, and
another once it's over. The snake speeds up as it grows.

On a second screen in Split, the board's screen is a gamepad for it: its
d-pad steers and A starts.
"""

import lvgl as lv
from applibs.app import keys
from applibs.ui import look as ui

from .game import DOWN, LEFT, RIGHT, UP, Game

#: Milliseconds a step takes at the start, and at the fastest.
STEP_MS = 220
FASTEST_MS = 90
#: How much quicker each bite makes it, in milliseconds.
QUICKER_MS = 6
#: Cells across the grid's short side.
SHORT_SIDE = 16
#: The colours of the board, the snake and the food.
FIELD = 0x101826
SNAKE = 0x7CB342
HEAD = 0xC5E1A5
FOOD = 0xEC407A

#: The keys and swipes that steer.
KEYS = {lv.KEY.UP: UP, lv.KEY.DOWN: DOWN, lv.KEY.LEFT: LEFT, lv.KEY.RIGHT: RIGHT}
SWIPES = {lv.DIR.TOP: UP, lv.DIR.BOTTOM: DOWN, lv.DIR.LEFT: LEFT, lv.DIR.RIGHT: RIGHT}


class Snake:
    """The game on *scope*'s screen: the grid, the score, the timer."""

    def __init__(self, scope):
        self.scope = scope
        W, H = scope.size
        root = scope.root
        top = ui.font.line_height + 12
        self.cell = max(6, min(W, H - top) // SHORT_SIDE)
        self.cols = W // self.cell
        self.rows = (H - top) // self.cell
        self.status = ui.label(root, "", ui.font, ui.WHITE)
        self.status.set_pos(12, 6)
        # The field takes the keys (it's in the focus group) and the swipes.
        field = ui.plain(lv.obj(root))
        field.set_pos((W - self.cols * self.cell) // 2, top)
        field.set_size(self.cols * self.cell, self.rows * self.cell)
        field.set_style_bg_color(lv.color_hex(FIELD), 0)
        field.set_style_bg_opa(lv.OPA.COVER, 0)
        field.add_flag(lv.obj.FLAG.CLICKABLE)
        field.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        keys.join(field, ring=False)
        if lv.group_get_default() is not None:
            lv.group_focus_obj(field)
        field.add_event_cb(self._key, lv.EVENT.KEY, None)
        field.add_event_cb(self._swipe, lv.EVENT.GESTURE, None)
        field.add_event_cb(lambda e: self.start(), lv.EVENT.CLICKED, None)
        self.field = field
        self.parts = []  # the snake's squares, the head's first
        self.food = self._square(FOOD)
        self.game = None
        self.timer = None
        self._show(Game(self.cols, self.rows))
        self.status.set_text("Snake: press Enter or tap to start")

    def _square(self, color):
        sq = ui.plain(lv.obj(self.field))
        sq.set_size(self.cell - 2, self.cell - 2)
        sq.set_style_bg_color(lv.color_hex(color), 0)
        sq.set_style_bg_opa(lv.OPA.COVER, 0)
        sq.set_style_radius(self.cell // 4, 0)
        sq.remove_flag(lv.obj.FLAG.CLICKABLE)
        return sq

    def _place(self, sq, cell):
        sq.set_pos(cell[0] * self.cell + 1, cell[1] * self.cell + 1)

    def _show(self, game):
        self.game = game
        while len(self.parts) < len(game.body):
            self.parts.append(self._square(SNAKE))
        while len(self.parts) > len(game.body):
            self.parts.pop().delete()
        for i, (sq, cell) in enumerate(zip(self.parts, game.body)):
            sq.set_style_bg_color(lv.color_hex(HEAD if i == 0 else SNAKE), 0)
            self._place(sq, cell)
        if game.food is None:
            self.food.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.food.remove_flag(lv.obj.FLAG.HIDDEN)
            self._place(self.food, game.food)

    def start(self):
        """Start a game, unless one is running."""
        if self.timer is not None:
            return
        self._show(Game(self.cols, self.rows))
        self.status.set_text("Score 0")
        self._run(STEP_MS)

    def _run(self, ms):
        if self.timer is not None:
            self.timer.deinit()
        self.ms = ms
        self.timer = self.scope.every(ms, self.step)

    def step(self, _t=None):
        """Move the snake one cell, and draw what changed."""
        game = self.game
        what = game.step()
        if what == "crashed":
            self.timer.deinit()
            self.timer = None
            self.status.set_text("Game over: %d. Enter or tap to play again" % game.score)
            return
        if what == "ate":
            # A new square becomes the head, so the tail stays where it is.
            self.parts.append(self._square(SNAKE))
            self.status.set_text("Score %d" % game.score)
            self._run(max(FASTEST_MS, self.ms - QUICKER_MS))
            if game.food is None:
                self.food.add_flag(lv.obj.FLAG.HIDDEN)
            else:
                self._place(self.food, game.food)
        # The old head becomes body, and the last square moves to the new head.
        self.parts[0].set_style_bg_color(lv.color_hex(SNAKE), 0)
        moved = self.parts.pop()
        moved.set_style_bg_color(lv.color_hex(HEAD), 0)
        self.parts.insert(0, moved)
        self._place(moved, game.body[0])

    def _key(self, e):
        direction = KEYS.get(e.get_key())
        if direction is not None and self.game is not None:
            self.game.turn(direction)

    def _swipe(self, e):
        indev = lv.indev_active()
        if indev is None:
            return
        direction = SWIPES.get(indev.get_gesture_dir())
        if direction is not None and self.game is not None:
            self.game.turn(direction)


def main(scope):
    return Snake(scope)
