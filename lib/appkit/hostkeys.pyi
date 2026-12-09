# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Type on a USB keyboard, and point with a USB mouse, on the board's host port."""

from typing import Any

from .pointer import Pointer

READ_MS: int

class HostKeys:
    """Sends what the keyboards in use type to `appkit.keys`, and moves a pointer with the mice in use."""

    registry: Any
    read_ms: int
    open: dict[str, Any]
    pointer: Pointer | None
    def __init__(self, registry: Any, read_ms: int = ..., look_ms: int | None = None) -> None: ...
    def in_use(self, kind: str = "keys") -> list[Any]:
        """The *kind* endpoints on the host port to read (`keys` or `pointer`): the chosen ones, or every one while none is chosen."""
    def update(self) -> None:
        """Open the keyboards and mice that came into use and close the ones that left."""
    def read(self) -> None:
        """Type what each open keyboard sent, and move the pointer as each open mouse did, since the last read."""
    def close(self) -> None:
        """Stop reading: close every keyboard and mouse, take the pointer away, and stop following `keys` and `pointer`."""
