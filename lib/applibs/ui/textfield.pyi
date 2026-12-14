# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A text field that takes any keyboard: the one on the screen, or a real one."""

from typing import Any, Callable

class TextField:
    """A one-line field on *parent*."""

    on_done: Callable[[str], Any] | None
    on_change: Callable[[str], Any] | None
    row: Any
    field: Any
    shown: Any
    def __init__(self, parent: Any, width: Any = None, text: str = '', placeholder: str = '', password: bool = False,
                 accept: str | None = None, max_length: int = 0, on_done: Callable[[str], Any] | None = None,
                 on_change: Callable[[str], Any] | None = None, font: Any = None,
                 height: int | None = None) -> None: ...
    def text(self) -> str: ...
    def set_text(self, text: str) -> None: ...
    def toggle_shown(self) -> None:
        """Show a password field's text, or hide it again."""
    def open(self) -> None:
        """Open the on-screen keyboard on it."""
