# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find and save the files a person brings or keeps: songs, photos, SoundFonts, models."""

from typing import Any, Callable

from . import data as data
from . import userfolders as userfolders
from .scope import AppScope

SD: str
DRIVE: str
DIR_MODE: int
BROWSERS: tuple[str, ...]
COMPUTER: dict[str, tuple[str, str]]
OLD_HOME: dict[str, str]

def host(platform: str | None = None) -> str:
    """`"board"`, `"computer"` or `"browser"`."""
def flash_root(platform: str | None = None) -> str:
    """The top of flash: `""`, or `/flash` on an STM32."""
def home_folder(name: str) -> str:
    """Kind `name`'s folder on a computer, where its new files go.

    Raises:
        OSError: the computer won't say where its user folders are.
    """
def labelled(name: str) -> list[tuple[str, str]]:
    """`[(label, folder)]` for a kind, in the order they're looked at: `drive`,
    `card`, `flash`, `data` on a board; `folder` and `old` on a computer."""
def folders(name: str) -> list[str]:
    """The folders a kind of file lives in, in the order they're looked at."""
def shown(path: str) -> str:
    """`path` as a person on this device writes it: with `\\` on Windows."""
def where_text(name: str) -> str:
    """Where to put a kind, for a message: a computer's one folder, or a
    board's places (`/sd/music, /music or /data/music`)."""
def find(name: str, filename: str) -> str | None:
    """The first `<folder>/<filename>` that exists, or None."""
def files(name: str, extensions: tuple[str, ...], deep: bool = False) -> list[str]:
    """Every file of a kind, from all its folders, as full paths."""
def write_folder(name: str) -> str:
    """The first folder a file of this kind can be written in, made if missing.

    Raises:
        OSError: none of them takes a file.
    """
def mount_card(write: bool = False) -> Any:
    """Mount the SD card at `SD`.

    Returns the card to pass to `unmount_card`; True when something else already
    has it mounted; False when there's no card, or while it's shared over USB
    as a drive.
    """
def card_shared() -> bool:
    """True while the card is handed over USB as a drive; the board stays off it then."""
def unmount_card(card: Any) -> None:
    """Undo `mount_card`; a mount that wasn't ours is left alone."""
def hold_card(scope: AppScope, write: bool = False) -> Any:
    """Mount the card alone while `scope`'s app is open; returns what `mount_card` did."""
def mount_drive(write: bool = False) -> Any:
    """Mount a USB flash drive at `DRIVE` where the USB host port is running.

    Returns the drive to pass to `unmount_drive`; True when one is mounted
    there already; False when there's none.
    """
def unmount_drive(drive: Any) -> None:
    """Undo `mount_drive`; a mount that wasn't ours is left alone."""
def mount(write: bool = False) -> tuple[Any, Any]:
    """Mount the SD card and a USB flash drive, each when there is one: `(card, drive)`."""
def unmount(mounted: tuple[Any, Any]) -> None:
    """Undo `mount`."""
def hold(owner: AppScope | object, write: bool = False, on_remount: Callable[[], None] | None = None) -> tuple[Any, Any]:
    """Mount the card and a USB drive while `owner` holds them: an app's scope until it closes, or anything that calls `release`."""
def release(owner: object) -> None:
    """Let go of what `hold` mounted for `owner`; the last holder unmounts it, and a mount made writable for it alone goes back to read-only."""
def holders() -> int:
    """How many hold the shared mount now."""
