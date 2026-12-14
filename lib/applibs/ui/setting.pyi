# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""One setting on one row: its name, and a switch, slider, choice or value."""

from typing import Any, Callable, Sequence

KINDS: tuple[str, ...]
HEIGHT: int

class SettingRow:
    """A row on *parent* named *text*, with a control of *kind* holding *value*."""

    kind: str
    on_change: Callable[[Any], Any] | None
    options: tuple[Any, ...]
    text: str
    row: Any
    name: Any
    subtitle: Any
    value: Any
    control: Any
    def __init__(self, parent: Any, text: str, kind: str = 'value', value: Any = None,
                 on_change: Callable[[Any], Any] | None = None, options: Sequence[Any] = (), lo: int = 0,
                 hi: int = 100, font: Any = None, subtitle: str | None = None, disabled: bool = False,
                 on_release: Callable[[int], Any] | None = None, icon: str | None = None) -> None: ...
    def set_options(self, options: Sequence[tuple[Any, str]], value: Any = None) -> None: ...
    def set(self, value: Any) -> None:
        """Show *value*, without calling *on_change*."""
