# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A press of any key, touch or button the board has."""

try:
    from time import ticks_diff, ticks_ms
except ImportError:  # CPython and CircuitPython have no ticks in time
    from multimer import ticks_diff, ticks_ms


class Press:
    """Hears the board's touch screen, its keys and its Boot button as one button.

    Call it as often as the program loops. It reads every source each time,
    so a board with none of them simply never reports a press.

    A press is a source going from up to down. A source that is already down
    on the first read, a stuck button or a finger left on the glass, isn't
    one: nothing is heard until every source has been seen up once.

    Args:
        board: a `Board`.

    Attributes:
        sources: the names of what it listens to, for a program to report.
    """

    def __init__(self, board):
        self._reads = []
        self.sources = []
        touch = board.eager("touch_read")
        if touch is not None:
            self._reads.append(lambda: bool(touch()))
            self.sources.append("touch")
        keys = board.eager("keypad_read")
        if keys is not None:
            self._reads.append(lambda: bool(keys()))
            self.sources.append("keys")
        button = board.get("boot_button")
        if button is not None:
            # A board can withdraw the button after this Press was made.
            self._reads.append(lambda: board.has("boot_button") and button.value() == 0)
            self.sources.append("Boot button")
        self._down_at = None
        self._armed = False

    def down(self):
        """True while anything is pressed."""
        for read in self._reads:
            try:
                if read():
                    return True
            except OSError:
                pass  # a touch controller that missed one read
        return False

    def __call__(self):
        """True once for each new press."""
        if self.down():
            if self._armed and self._down_at is None:
                self._down_at = ticks_ms()
                return True
            return False
        self._armed = True
        self._down_at = None
        return False

    def held_ms(self):
        """How long the current press has lasted, in ms, or None between presses."""
        if self._down_at is None:
            return None
        return ticks_diff(ticks_ms(), self._down_at)
