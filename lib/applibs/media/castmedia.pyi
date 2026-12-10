# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Cast media: a TV or speaker that plays DLNA plays this device's videos, music and photos, and a Roku TV lists them."""

from typing import Any

from applibs.app import services

KIND: str
SERVE_MS: int
WATCH_MS: int
LOOK_MS: int
KINDS: tuple[tuple[str, tuple[str, ...]], ...]
DONE: tuple[str, ...]
ON_TV: str
SHELVES: tuple[tuple[str, str], ...]

def media() -> list[tuple[str, list[str]]]:
    """Every file it can cast, kind by kind: ``[(kind, [path, ...]), ...]``."""

def title_of(path: str) -> str:
    """What a receiver shows for *path*: the file's name without its folder or extension."""

class CastMedia(services.Service):
    """The cast media service: Cast takes it with ``services.get("castmedia")``."""

    target: Any
    status: str
    path: str | None
    url: str | None
    showing: str
    state: str
    position: int
    duration: int
    served: int
    @staticmethod
    def plays_on(ep: Any) -> bool:
        """Whether it plays files on the ``cast.target`` *ep*: a DLNA renderer or a Roku."""
    def play(self, path: str, title: str | None = None) -> None:
        """Play *path* on the chosen receiver: a file on this device, or an ``http://`` URL."""
    def steps(self, title: str | None = None) -> str:
        """Where to find *title* on the chosen Roku, or "" when no Roku is chosen."""
    def pause(self) -> None:
        """Pause what's playing."""
    def resume(self) -> None:
        """Play on after `pause`."""
    def stop_playing(self) -> None:
        """Stop what's playing. The receiver stays chosen for the next file."""
    def now(self) -> dict[str, Any]:
        """What's playing: path, title, target, state, position, duration and served."""
    def stats(self) -> dict[str, int]:
        """The file server's counters, or {} while it isn't serving."""
