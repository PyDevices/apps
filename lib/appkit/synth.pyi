# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The device's own General MIDI synth, "Board synth" under MIDI out, there for every app."""

from typing import Any

SETTINGS_FILE: str
KEY: str
LOCAL_ID: str
LABEL: str
RATE: int
CHANNELS: int
CODEC_VOLUME: int
QUIET_MS: int
DROP_MS: int
FILL_MS: int
KEEP_UP_MS: int
WATCH_MS: int
MIDI_MS: int
HOST_SYNTHS: tuple[str, ...]
HOST: str
SOUNDFONTS: str
HUB_PROVIDER: str
BROWSERS: tuple[str, ...]
DESKTOP: bool
DEFAULTS: dict[str, Any]

def settings(path: str | None = None) -> dict[str, Any]:
    """The synth's settings: `DEFAULTS` with what's kept laid over them."""

def save(changes: dict[str, Any], path: str | None = None) -> dict[str, Any]:
    """Keep *changes* and apply them to the running synth; returns the settings now."""

def soundfonts() -> list[tuple[str, int | None]]:
    """``[(path, bytes)]``: every ``.sf2`` where `appkit.places` keeps ``soundfonts``."""

def host_synths() -> list[str]:
    """The computer's own General MIDI synths its MIDI system lists, by name."""

def budget() -> int | None:
    """The most bytes of samples the bank keeps on this device by default."""

class Synth:
    """The synth service, and the midiports backend "Board synth" is listed by."""

    DIRECTIONS: tuple[str, ...]
    NAMES: dict[str, str]
    LOCAL_IDS: bool
    app: Any
    registry: Any
    settings: dict[str, Any]
    module: Any
    bank: str | None
    error: str | None
    out: Any
    playing: bool
    loads: int
    master: float | None
    device: Any
    def __init__(self, app: Any = None, registry: Any = None, settings_now: dict[str, Any] | None = None) -> None: ...
    def available(self) -> list[Any]: ...
    def open_port(self, info: Any) -> Any: ...
    def write(self, buf: bytes | bytearray | memoryview, nbytes: int | None = None) -> None:
        """MIDI bytes for the synth: the bank opens on the first, and the synth joins the pump."""
    def feed(self, buf: bytes | bytearray | memoryview, nbytes: int | None = None) -> None:
        """The same as `write`."""
    def load(self) -> Any:
        """Open the bank now, if it isn't: the module, or None with the reason in `error`."""
    def shed(self) -> bool:
        """Give back the bank and the pump while nothing sounds; True when something was let go."""
    def drop(self) -> None:
        """Close the bank and let its mount go; the next note opens it again."""
    def panic(self) -> None:
        """Every note off now."""
    def apply(self, now: dict[str, Any]) -> None:
        """Take new settings."""
    def step_aside(self, owner: str) -> None:
        """Stop reading MIDI in while *owner* (an app that reads it itself) runs."""
    def step_back(self, owner: str) -> None:
        """*owner* is done: read MIDI in again, when it's on."""

def register(app: Any = None, registry: Any = None) -> Synth | None:
    """Start the synth, once, when it's on in Settings, and list "Board synth" under MIDI out."""

def unregister() -> None:
    """Take "Board synth" off the list and close what it holds."""

def get() -> Synth | None:
    """The running synth, or None when it's off in Settings."""

def shed() -> bool:
    """Have the synth give back its bank when nothing sounds; True when it did."""
