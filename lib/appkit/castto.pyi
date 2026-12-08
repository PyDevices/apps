# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Cast to: a file action that plays a video, song or photo on a TV."""

from typing import Any

LABEL: str
KIND: str
STATES: dict[str, str]

def castable(path: str) -> bool:
    """Whether a receiver can play *path*: a video, song or photo."""

def run(scope: Any, path: str) -> Any:
    """Play *path* on the receiver chosen under Cast to, and show what's playing over *scope*'s screen."""
