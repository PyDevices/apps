# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Receive files: a phone or computer sends files to the board over Bluetooth."""

from typing import Any

from applibs.app.services import Service

TICK_MS: int
WRITE_MS: int
CHUNK: int
SHOW_MS: int
MAX_BYTES: int
MIN_BYTES: int
KIND: str
RADIO: str

def pull_card(addr: bytes) -> str:
    """Ask a paired device for its owner's contact card. Return the saved path."""
def safe_name(name: str) -> str:
    """A sender's file name as one that can be saved here."""
def free_path(folder: str, name: str) -> str:
    """``folder/name``, or ``folder/name (2).ext`` and up when that's taken."""

class FileReceiver(Service):
    """The Receive files service."""

    bits: Any
    bt: Any
    push: Any
    was_on: bool
    saved: int
    last: tuple[str, str | None, str | None, int] | None
    def __init__(self, app: Any, settings: dict[str, Any], bits: Any = None) -> None: ...
    def notice(self) -> tuple[str, str] | None:
        """``(icon, text)`` for the bar, or None."""
