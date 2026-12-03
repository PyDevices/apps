# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Type on a Bluetooth keyboard, and point with a Bluetooth mouse."""

from typing import Any

READ_MS: int
POINTER_PX: int

def hid_modifiers(mod: int) -> int:
    """A HID report's modifier byte for an `events.Key`'s `KMOD_*` mask."""

class BtInput:
    """Sends what the chosen Bluetooth keyboards type to `appkit.keys`, and moves a pointer with the chosen mice."""

    registry: Any
    read_ms: int
    caps: bool
    typed: int
    pointer: Any
    cursor: Any
    x: int
    y: int
    down: bool
    def __init__(self, registry: Any, read_ms: int = ..., look_ms: int | None = None) -> None: ...
    def in_use(self) -> bool:
        """Whether a Bluetooth keyboard or mouse is chosen."""
    def update(self) -> None:
        """Read while a keyboard or a mouse is chosen, and stop when none is."""
    def read(self) -> None:
        """Type what the keyboards sent, and move the pointer, since the last read."""
    def close(self) -> None:
        """Stop reading and stop following `keys` and `pointer`."""
