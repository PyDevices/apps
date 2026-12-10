# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open a file in the app that handles it."""

from collections.abc import Collection, Mapping
from typing import Any

def ending(path: str) -> str:
    """*path*'s ending in lower case, with its dot (``".mp3"``), or ``""``."""
def handlers(path: str, info: Mapping[str, Mapping[str, Any]], names: Collection[str] | None = None,
             skip: Collection[str] = ()) -> list[tuple[str, str]]:
    """The apps that open *path*: ``[(name, title), ...]`` in title order."""
def scope_handlers(scope: Any, path: str) -> list[tuple[str, str]]:
    """`handlers` for the app whose *scope* this is, without the app itself."""
def open(scope: Any, path: str, title: str = "Open with") -> int:
    """Open *path* in the app that handles it; returns how many apps open it."""
