# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Listen for Link activity while another app is open."""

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
    plays_audio: bool
    side: str | None
    side_label: str | None
    def notice(self) -> tuple[str, str] | None: ...
    def handoff(self, user: str) -> Any:
        """Pause for the app and give it the live link when there is an alert."""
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

    peer_key: str
    def sound(self) -> bool:
        """Whether the monitor's sound is playing now."""
    def notice(self) -> tuple[str, str] | None:
        """``(icon, text)`` for the bar while the room's sound plays, else None."""

class WalkieListener(_Listener):
    icon: str
    message: str

class HandsFreeListener(_Listener):
    icon: str
    message: str

class VideoDoorbellListener(_Listener):
    icon: str
    message: str
    peer_key: str

class VideophoneListener(_Listener):
    icon: str
    message: str

class SurveillanceListener(_Listener):
    icon: str
    message: str
    name_key: str
