# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split: the app on the second screen, and the board's screen as its controller."""

from typing import Any

SURFACES: dict[str, tuple[str, str]]
DEFAULT: str

def register(name: str, module: str, cls: str) -> None:
    """List a surface of your own under `name`: `module`'s class `cls`."""
def surface_class(name: str) -> type:
    """The class for surface `name`, imported now. Raises ValueError for one with no such name."""

class Control:
    """What the board's screen is while an app is on the second screen in Split: ``scope.control``."""

    scope: Any
    room: Any
    display: Any
    where: str
    surface: Any
    name: str | None
    def __init__(self, scope: Any, room: Any, display: Any, where: str = "", name: str | None = None) -> None: ...
    def show(self, name: str) -> Any:
        """Make the board's screen the surface `name`, closing the one before. Returns the surface."""
    def close(self) -> None:
        """Close the surface, and give the keyboard the bottom of the board's screen again."""
