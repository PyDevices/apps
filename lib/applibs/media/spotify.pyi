# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Spotify speaker: Spotify plays through the board, whatever app is open."""

from typing import Any

from applibs.app.services import Service

FOLDER: str
CRED_FILE: str
CONFIG_FILE: str
DEFAULT_NAME: str
DEFAULT_VOLUME: int
RATE: int
PUMP_MS: int
IDLE_TICK_MS: int
IDLE_MS: int
RING_SECONDS: int
SAVE_MS: int
HOST_SECONDS: int
USER: str
SILENCE: bytes

def folder() -> str:
    """The Spotify app's data folder, where the speaker keeps its pairing."""

def config() -> dict[str, Any]:
    """The speaker's name and starting volume: ``{"name", "volume"}``."""

def open_output(fmt: Any, device: str | None = None) -> tuple[Any, Any, Any]:
    """Open a sound output for *fmt*: ``(host, stream, transport)``."""

class Output:
    """The speaker's sound output, as earful writes to it: opened on the first write."""

    fmt: Any
    device: str | None
    volume: int
    host: bool
    opened: int
    def __init__(self, fmt: Any, device: str | None = None) -> None: ...
    @property
    def open(self) -> bool:
        """True while the output holds sound buffers."""
    def close(self) -> None:
        """Give the output back."""
    def move(self, device: str | None) -> None:
        """A computer's speaker plays on *device* from here."""
    def write(self, buf: Any) -> int: ...
    def space(self) -> int: ...
    def queued_size(self) -> int: ...
    def service(self) -> None: ...
    def clear(self) -> None: ...
    def set_volume(self, volume: int) -> None: ...

class Speaker(Service):
    """The Spotify speaker service."""

    name_shown: str
    volume: int
    dev: Any
    out: Output | None
    status: str
    active: bool
    def __init__(self, app: Any, settings: dict[str, Any]) -> None: ...
    def say(self, text: str) -> None:
        """Set `status`, and tell the listeners."""
