# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How far along something is, or how loud: a progress bar, a level meter and a segment meter."""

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
    def __init__(self, parent: Any, w: int, h: int = 10, color: Any = None, symmetric: bool = False) -> None: ...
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

class Segments:
    """A meter of lit segments, green, amber and red, filling up or to the right."""

    GAP: int
    LEGEND_H: int
    base: Any
    count: int
    level: float
    def __init__(
        self,
        parent: Any,
        w: int,
        h: int,
        count: int = 16,
        vertical: bool = True,
        colors: tuple[Any, Any, Any, Any] | None = None,
        legend: str = "",
        legend_color: Any = None,
    ) -> None: ...
    def set(self, level: float) -> None: ...
    def lit(self) -> int:
        """How many segments are lit now: for a check."""
