# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play an app's MIDI in from the board's own screen: "This board's screen" under MIDI in."""

from typing import Any

KIND: str
NAME: str
LOCAL_ID: str
ID: str
LABEL: str
LIMIT: int

def open(registry: Any = None) -> Any:
    """List "This board's screen" under MIDI in and choose it beside the inputs chosen now; returns the port to write to, or None with no MIDI here."""
def close() -> None:
    """One user is done: the last takes it off the list and out of the choice."""
def is_open() -> bool:
    """Whether "This board's screen" is listed now."""
