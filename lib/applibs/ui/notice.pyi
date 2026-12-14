# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Ask before doing something, and say that something happened."""

from typing import Any, Callable

TOAST_MS: int

class Confirm:
    """The question over the app."""

    on_yes: Callable[..., Any]
    on_no: Callable[[], Any] | None
    back: Any
    box: Any
    field: Any
    group: Any
    no: Any
    yes: Any
    def __init__(self, title: str, text: str | None, yes: str, on_yes: Callable[..., Any], field: str | None = None,
                 danger: bool = False, on_no: Callable[[], Any] | None = None, cancel: bool = True, parent: Any = None) -> None: ...
    def close(self) -> None: ...
    def is_open(self) -> bool: ...

def confirm(title: str, text: str | None, yes: str, on_yes: Callable[..., Any], field: str | None = None,
            danger: bool = False, on_no: Callable[[], Any] | None = None, cancel: bool = True, parent: Any = None) -> Confirm:
    """Ask *title* with *yes* and Cancel; returns the `Confirm`."""
class Toast:
    """A toast in the given app area."""

    box: Any
    label: Any
    detail: Any
    def __init__(self, parent: Any, on_tap: Callable[[Any], Any] | None = None) -> None: ...
    def show(self, text: str, ms: int = ..., detail: str | None = None, item: Any = None) -> None: ...
    def hide(self) -> None: ...

def toast(text: str, ms: int = ...) -> None:
    """Show *text* at the foot of the screen for *ms*."""
def toast_text() -> str | None:
    """The toast showing now, or None."""
