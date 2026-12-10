# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Split: the app on the second screen, and the board's screen as its controller."""

from typing import Any, Callable

SURFACES: dict[str, tuple[str, str]]
FROM_APPS: dict[str, tuple[str, str, str]]
DEFAULT: str
MIDI: str
OWN: str

def register(name: str, module: str, cls: str) -> None:
    """List a surface of your own under `name`: `module`'s class `cls`."""
def surface_class(name: str, launcher: Any = None) -> type:
    """The class for surface `name`, imported now; one that comes with an app is found through `launcher`. Raises ValueError for one with no such name, or whose app isn't installed."""

class Own:
    """The surface an app draws itself (``"split": "own"``): its module's ``split(scope, surface)`` builds on `room`."""

    control: Control
    room: Any
    display: Any
    def __init__(self, control: Control) -> None: ...
    def close(self) -> None: ...

class Control:
    """What the board's screen is while an app is on the second screen in Split: ``scope.control``."""

    scope: Any
    room: Any
    display: Any
    where: str
    surface: Any
    name: str | None
    def __init__(self, scope: Any, room: Any, display: Any, where: str = "", name: str | None = None, later: bool = False) -> None: ...
    def ready(self) -> None:
        """Show the surface the app gets, if nothing is showing yet: the one it asked for, or the default."""
    def follows_midi(self) -> None:
        """The app follows MIDI in: an app that asked for no surface gets the MIDI one."""
    def show(self, name: str) -> Any:
        """Make the board's screen the surface `name`, closing the one before. Returns the surface."""
    def apart(self, build: Callable[[], Any]) -> Any:
        """Call ``build()`` with a focus group of the surface's own as LVGL's default, and return what it returns."""
    def close(self) -> None:
        """Close the surface, and give the keyboard the bottom of the board's screen again."""
