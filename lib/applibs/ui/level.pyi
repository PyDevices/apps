# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How far along something is, or how loud: a progress bar and a level meter."""

from typing import Any

AMBER: float
RED: float
HOLD_MS: int
FALL: float

class Progress:
    """A bar from 0.0 (empty) to 1.0 (full)."""

    bar: Any
    label: Any
    value: float
    def __init__(self, parent: Any, w: int, h: int = 10, color: Any = None) -> None: ...
    def set(self, fraction: float, text: str | None = None) -> None: ...

def zone_color(fraction: float) -> Any:
    """Green, amber or red for a level at *fraction* of the full scale."""

class Level:
    """A level meter that jumps up and falls back, with a peak mark."""

    vertical: bool
    floor_db: float
    base: Any
    size: int
    fill: Any
    mark: Any
    w: int
    h: int
    level: float
    peak: float
    held: int
    def __init__(self, parent: Any, w: int, h: int, vertical: bool = False, floor_db: float = -48) -> None: ...
    def set(self, level: float) -> None: ...
    def set_db(self, db: float) -> None: ...
    def lit(self) -> int:
        """How many pixels the bar fills now."""
