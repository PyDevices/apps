# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Quick settings: the panel that drops down from the bar."""

from collections.abc import Callable
from typing import Any

WIDTH: int
ROW: int
BACKGROUND: int
FOREGROUND: int
ACCENT: int

def sliders() -> list[str]:
    """The sliders this device has, `["brightness", "volume"]` or fewer."""
def available() -> bool:
    """Whether this device has anything for quick settings to set."""

class QuickSettings:
    """The panel, under a bar `top` px tall, made hidden."""

    group: Any
    rows: dict[str, Any]
    said: Any
    root: Any
    panel: Any
    buttons: dict[str, Any]
    def __init__(
        self,
        top: int = 0,
        on_connections: Callable[[], object] | None = None,
        on_settings: Callable[[], object] | None = None,
        parent: Any = None,
    ) -> None: ...
    def is_open(self) -> bool: ...
    def open(self) -> None:
        """Drop the panel down over everything, its sliders where the levels are now."""
    def close(self) -> None:
        """Put the panel away; what was set stays set."""
    def toggle(self) -> None:
        """Open it, or close it when it's open."""
