# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Choose one of a list: a page over the running app, one row per option."""

from typing import Any, Callable, Sequence

ROW: int

class Choice:
    """The open page: *title*, the *options*, *chosen* marked."""

    options: tuple[Any, ...]
    on_choose: Callable[[Any], Any]
    on_cancel: Callable[[], Any] | None
    back: Any
    box: Any
    rows: list[Any]
    group: Any
    cancel: Any
    def __init__(self, title: str, options: Sequence[Any], chosen: Any, on_choose: Callable[[Any], Any],
                 on_cancel: Callable[[], Any] | None = None, danger: Sequence[Any] = (), parent: Any = None) -> None: ...
    def close(self) -> None:
        """Take the page away, if it's still open."""
    def is_open(self) -> bool: ...

def choose(title: str, options: Sequence[Any], chosen: Any, on_choose: Callable[[Any], Any],
           on_cancel: Callable[[], Any] | None = None, danger: Sequence[Any] = (), parent: Any = None) -> Choice:
    """Open a `Choice` page; returns it."""
