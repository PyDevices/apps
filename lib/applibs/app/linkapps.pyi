# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How each Link app is set up: which side it is, the names it goes by, and
where it finds the other side."""

from typing import Any

KINDS: tuple[str, ...]
NAME_MAX: int
PASSWORD_MIN: int
PASSWORD_MAX: int
APPS: dict[str, dict[str, Any]]
LISTENERS: dict[str, str]

def fields(app: str) -> list[dict[str, Any]]:
    """App *app*'s fields, as Settings shows them."""
def title(app: str) -> str:
    """What the launcher calls *app*."""
def defaults(app: str) -> dict[str, Any]:
    """*app*'s settings when nothing is saved."""
def saved(app: str) -> dict[str, Any]:
    """*app*'s settings as kept, each as it's typed."""
def address(text: str | None, port: int) -> tuple[str, int] | None:
    """``(host, port)`` from an address typed as ``host`` or ``host:port``; None for blank."""
def config(app: str) -> dict[str, Any]:
    """*app*'s settings, ready to use: the address as ``(host, port)`` or None to search."""
def check(kind: str, value: Any, extra: Any = None) -> Any:
    """*value*, as typed into a field of *kind*, made ready to keep. Raises ValueError."""
def save(app: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Keep *changes* for *app*, each checked first. Returns the settings now kept."""
