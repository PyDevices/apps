# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A Roku's own media player, driven over ECP, for the Cast media service."""

from collections.abc import Callable

PORT: int
PLAYER: str
TIMEOUT: int
STATES: dict[str, str]

def quote(text: str) -> str:
    """*text* escaped for a URL's query: every byte but letters, digits and ``-_.~``."""

def request(host: str, method: str, path: str, timeout: float = ...) -> tuple[int, str]:
    """``(status, body)`` of one ECP request to the Roku at *host*."""

class Player:
    """The media player of the Roku at *host*."""

    host: str
    def __init__(self, host: str, request: Callable[[str, str, str], tuple[int, str]] | None = None) -> None: ...
    def play(self, url: str, title: str = "", mime: str | None = None) -> None:
        """Open the player on *url*. *mime* says whether it's a video, a song or a photo."""
    def state(self) -> str:
        """What it's doing, in a DLNA renderer's words."""
    def position(self) -> tuple[int, int]:
        """``(seconds in, seconds long)`` of what it plays; 0 where it doesn't say."""
    def pause(self) -> None:
        """Pause, when it's playing."""
    def resume(self) -> None:
        """Play on, when it's paused."""
    def stop(self) -> None:
        """Close the player: the TV goes back to the Roku's home screen."""
