# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The card a ringing alarm shows over whatever app is open."""

from typing import Any

BG: int
SNOOZE: Any
STOP: Any

class Card:
    """The ringing card, made hidden; `open` shows it."""

    service: Any
    group: Any
    root: Any
    time: Any
    label: Any
    snooze_button: Any
    stop_button: Any
    def __init__(self, service: Any, parent: Any = None) -> None: ...
    def is_open(self) -> bool: ...
    def open(self, ring: dict[str, Any]) -> None:
        """Show *ring* over everything."""
    def close(self) -> None:
        """Hide it."""
