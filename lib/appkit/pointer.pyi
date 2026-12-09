# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw a pointer over the screen and move it with a mouse."""

from typing import Any

POINTER_PX: int

class Pointer:
    """An LVGL pointer input and the dot that shows where it is."""

    width: int
    height: int
    x: int
    y: int
    down: bool
    cursor: Any
    indev: Any
    def __init__(self) -> None: ...
    def move(self, dx: int, dy: int) -> None:
        """Move by *dx*, *dy* pixels, stopping at the screen's edges."""
    def button(self, down: bool) -> None:
        """The left button went down (True) or up (False)."""
    def show(self, shown: bool) -> None:
        """Show the dot, or hide it while no mouse is in use."""
    def close(self) -> None:
        """Take the pointer input and its dot away."""
