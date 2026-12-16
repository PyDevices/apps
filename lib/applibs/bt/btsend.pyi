# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send over Bluetooth: a file an app holds goes to a paired phone or computer."""

from typing import Any, Callable

LABEL: str
RADIO: str
USER: str
TICK_MS: int
WAIT_MS: int
MAX_BYTES: int
TYPES: dict[str, str]

def available() -> bool:
    """Whether this board can send: btclassic with Object Push."""
def offer(bits: Any = None) -> bool:
    """Offer "Send over Bluetooth" on every file, where the board can send."""
def takes(path: str) -> bool:
    """Whether *path* is a file that can go: not a folder, not empty."""
def address(addr: bytes) -> str:
    """*addr*, 6 bytes, as ``"9C:5F:B0:56:67:1B"``."""
def devices() -> list[tuple[bytes, str]]:
    """``[(addr, name), ...]``: the Bluetooth Classic devices the board is paired with."""

class Send:
    """One file going to one device."""

    path: str
    name: str
    addr: bytes
    on_done: Callable[[str | None], object]
    app: Any
    size: int
    bt: Any
    push: Any
    own: bool
    was_on: bool
    timer: Any
    began: int | None
    why: str | None
    done: bool
    def __init__(self, path: str, addr: bytes, on_done: Callable[[str | None], object], app: Any = None) -> None: ...
    def start(self) -> None:
        """Read the file and begin sending it."""

def get_card(scope: Any) -> Any:
    """Choose a device to ask for its owner's contact card."""
def run(scope: Any, path: str) -> Any:
    """The file action: the paired devices to send *path* to, then how it went."""
