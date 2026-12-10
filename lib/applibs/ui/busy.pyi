# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show that something is working: a spinning arc, with a line of text."""

from typing import Any

SPIN_MS: int

class Busy:
    """A spinner with its text beside it, hidden until started."""

    row: Any
    size: int
    spinner: Any
    text: Any
    def __init__(self, parent: Any, size: int | None = None, font: Any = None) -> None: ...
    def start(self, text: str = '') -> None: ...
    def stop(self) -> None: ...
    def is_busy(self) -> bool: ...
