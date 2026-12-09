# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The listening side of two Link apps, kept running whatever app is open."""

from typing import Any

from .services import Service

RATE: int
TICK_MS: int
LOOK_MS: int
SHOW_MS: int

def chime(rate: int = 16000) -> bytes:
    """Two falling notes that fade, as 16-bit mono PCM: the doorbell's chime."""

class _Listener(Service):
    app_name: str
    link: Any
    intercom: Any
    finder: Any
    setup: dict[str, Any] | None
    paused: str | None
    def listening(self) -> bool:
        """Whether it's listening now: running, and not stepped aside for its app."""
    @property
    def stats(self) -> dict[str, Any]:
        """The intercom's counts; empty while paused."""
    def restart(self) -> None:
        """Start again with the names and port kept now."""

class DoorbellChime(_Listener):
    """Doorbell's house side, as a service: the chime and the visitor."""

    rings: int
    def notice(self) -> tuple[str, str] | None:
        """``(icon, text)`` for the bar for a while after a ring, else None."""

class BabyListener(_Listener):
    """Baby monitor's listener side, as a service."""

    def sound(self) -> bool:
        """Whether the monitor's sound is playing now."""
    def notice(self) -> tuple[str, str] | None:
        """``(icon, text)`` for the bar while the room's sound plays, else None."""
