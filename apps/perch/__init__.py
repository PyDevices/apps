# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Huey's Perch: Huey the chameleon at the coast, a workbench and a desk, drawn as vectors.

Every picture is shapes built in Python and drawn by svgio at this screen's
size. Touch the chameleon and he answers. Touch anywhere else for four
buttons: the next place, the next season or time of day (at the workbench,
the next set of colours), a closer view of the same drawing, and something
for him to do. With a knob, a press is a touch on him and a turn brings the
buttons in.
"""

import lvgl as lv
from applibs.ui import glass
from applibs.app import keys

from .stage import TICK_MS, Stage

_DOCK_TICKS = 4000 // TICK_MS  # the buttons stay this long after the last touch
_FADE_TICKS = 8
_GLASS = glass.GLASS
_TURNS = ("tongue", "stroll", "hold", "turn", "look")  # what the star asks for, by turns


class _Dock:
    """Four round buttons down the right side, there when touched and gone soon after.

    The chameleon keeps to the left and the middle of every place, so this
    side is the one he is never behind.
    """

    def __init__(self, root, size, actions):
        w, h = size
        side = glass.side(w, h)
        gap = side // 4
        self.bar = glass.pane(lv.obj(root))
        self.bar.set_size(side + 2 * gap, len(actions) * side + (len(actions) + 1) * gap)
        self.bar.set_style_radius(lv.RADIUS_CIRCLE, 0)
        # clear of a round screen's edge
        self.bar.align(lv.ALIGN.RIGHT_MID, -max(8, w // 28), 0)
        self.buttons = []
        for i, (icon, action) in enumerate(actions):
            button = lv.obj(self.bar)
            glass.key(button, icon)
            button.set_size(side, side)
            button.set_pos(gap, gap + i * (side + gap))
            button.set_style_radius(lv.RADIUS_CIRCLE, 0)
            button.add_event_cb(self._pressed(action), lv.EVENT.CLICKED, None)
            # A knob turned onto a button brings the dock in, and keeps it
            # while one of its buttons has focus.
            keys.join(button)
            button.add_event_cb(lambda _e: self.show(), lv.EVENT.FOCUSED, None)
            self.buttons.append(button)
        self.left = 0
        self._away()

    @property
    def away(self):
        """True while the buttons are gone."""
        return self.left <= 0

    def _away(self):
        # Gone but not hidden: LVGL's focus passes over a hidden object, and
        # a knob turns onto these to bring them back. Out of sight and out
        # of a finger's reach, a touch where they were lands on the screen.
        self.bar.set_style_opa(0, 0)
        for obj in [self.bar] + self.buttons:
            obj.remove_flag(lv.obj.FLAG.CLICKABLE)

    def _pressed(self, action):
        def on_click(_event):
            self.show()
            action()

        return on_click

    def show(self):
        self.left = _DOCK_TICKS
        self.bar.set_style_opa(255, 0)
        for obj in [self.bar] + self.buttons:
            obj.add_flag(lv.obj.FLAG.CLICKABLE)

    def tick(self):
        for button in self.buttons:
            if button.has_state(lv.STATE.FOCUS_KEY):
                self.left = max(self.left, _FADE_TICKS + 1)
        if self.left <= 0:
            return
        self.left -= 1
        if self.left == 0:
            self._away()
        elif self.left < _FADE_TICKS:
            self.bar.set_style_opa(255 * self.left // _FADE_TICKS, 0)


def main(scope):
    root = scope.root
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    root.set_style_pad_all(0, 0)
    root.set_style_border_width(0, 0)
    root.set_style_bg_color(lv.color_hex(_GLASS), 0)
    root.set_style_bg_opa(255, 0)
    stage = Stage(root, scope.size)
    turn = [-1]

    def something():
        turn[0] = (turn[0] + 1) % len(_TURNS)
        stage.cues.append(_TURNS[turn[0]])

    # The screen joins the knob's focus first, so its first press pokes
    # him; a turn goes on to the dock's buttons.
    keys.join(root, ring=False)
    dock = _Dock(
        root,
        scope.size,
        (
            ("photo_library", stage.next_place),
            ("wb_sunny", stage.next_variant),
            ("search", stage.next_view),
            ("star", something),
        ),
    )

    point = lv.point_t()

    def touched(_event):
        indev = lv.indev_active()
        if indev is None:
            return
        if keys.by_knob():
            # A knob's press on the screen is a touch on the chameleon.
            stage.poke()
            return
        indev.get_point(point)
        if not stage.tap(point.x, point.y):
            dock.show()

    root.add_flag(lv.obj.FLAG.CLICKABLE)
    root.add_event_cb(touched, lv.EVENT.CLICKED, None)

    def tick(_timer=None):
        stage.tick()
        dock.tick()

    scope.every(TICK_MS, tick)
    scope.on_close(stage.close)
    # for whoever drives the app from outside: a test, a screenshot script
    scope.perch = (stage, dock)
