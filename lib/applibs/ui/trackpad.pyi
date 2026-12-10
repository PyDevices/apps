# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The board's screen as a trackpad for the second screen, in Split."""

from typing import Any, Iterable

from .split import Control

TAP_MS: int
TAP_PX: int
GAIN: float
FAST_PX: int
FAST_GAIN: float
JUMP_SHARE: int
SCROLL_GAIN: int
STRIP_PCT: int
POINTER_PX: int
READ_MS: int
PAD: int
STRIP: int
MUTED: int

def fingers(devices: Iterable[Any]) -> int:
    """How many fingers the board's touch panel has down now."""
def scroll_target(obj: Any, dx: int, dy: int) -> Any:
    """The object a scroll of `dx`, `dy` moves: `obj` or the nearest parent with room that way, or None."""

class Trackpad:
    """A relative pointer on the second screen, driven from the board's."""

    control: Control
    width: int
    height: int
    x: int
    y: int
    clicks: int
    scrolls: int
    pad: Any
    strip: Any
    cursor: Any
    pointer: Any
    def __init__(self, control: Control) -> None: ...
    def move(self, dx: int, dy: int) -> None:
        """Move the pointer for a finger that moved `dx`, `dy` on the board."""
    def click(self) -> None:
        """Click where the pointer is."""
    def scroll(self, dx: int, dy: int) -> Any:
        """Scroll what's under the pointer by `dx`, `dy`. Returns what scrolled, or None."""
    def close(self) -> None:
        """Take the pointer off the second screen."""
