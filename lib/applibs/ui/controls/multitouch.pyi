# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play several keys or pads at once, one finger on each."""
from collections.abc import Callable, Iterable
from typing import Any

class MultiTouch:
    """Follow every finger over a set of targets, each played on its own."""

    def __init__(
        self,
        devices: Iterable[Any],
        subscribe: Callable[[Any, Callable[..., None], Any], Any] | None = None,
    ) -> None: ...
    @property
    def active(self) -> bool:
        """True when the screen reports every finger, so targets play together."""
    @property
    def held(self) -> int:
        """How many fingers (the mouse among them) are on a target now."""
    def add(
        self,
        obj: Any,
        down: Callable[[int, int], None],
        up: Callable[[], None],
        move: Callable[[int, int], None] | None = None,
        lock: bool = False,
    ) -> None:
        """Play `obj`: `down(x, y)` when a finger lands or slides onto it, `move(x, y)` as it moves there, `up()` when it lifts or slides off."""
    def clear(self) -> None:
        """Forget every target, letting go of what's held first."""
    def close(self) -> None:
        """Let go of everything and stop listening to the devices."""
