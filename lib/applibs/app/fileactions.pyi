# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What you can do with a file an app holds: cast it to a TV, send it to a phone."""

from collections.abc import Callable
from typing import Any

_Test = Callable[[str], bool]
_Run = Callable[[Any, str], Any]

def register(label: str, test: _Test, run: _Run) -> None:
    """Offer *label* on every file *test* accepts; a tap calls ``run(scope, path)``."""

def unregister(label: str) -> None:
    """Stop offering *label*. Unknown labels are ignored."""

def offered() -> list[str]:
    """The labels registered now, in order."""

def actions(path: str) -> list[tuple[str, _Run]]:
    """``[(label, run), ...]``: the actions that take *path*."""

def listen(cb: Callable[[], Any]) -> Callable[[], Any]:
    """Call ``cb()`` whenever an action is registered or unregistered. Returns *cb*."""

def unlisten(cb: Callable[[], Any]) -> None: ...
def button(parent: Any, scope: Any, path_of: Callable[[], str | None], text: str = "Share", font: Any = None) -> Any:
    """A button on *parent* that lists what can be done with ``path_of()``."""

def refresh(b: Any) -> None:
    """Show or hide *b*, made by `button`, for the file it holds now."""

def menu(scope: Any, path: str) -> Any:
    """Over the app's screen, the actions that take *path*, and Cancel."""
