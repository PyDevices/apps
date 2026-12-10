# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""One volume for everything the board plays."""

from typing import Any, TypeVar

_T = TypeVar("_T")

LOW: int
FULL: int

def level() -> int:
    """The saved level, `LOW` to `FULL`; `FULL` when none is saved."""
def can_set() -> bool:
    """Whether outputs the board opens play at the device's volume."""
def set_level(pct: int, save: bool = True) -> str | None:
    """Put every open output at `pct` percent of its own level now and, with `save`, every output after."""
def current() -> int:
    """The level outputs play at now: the saved one, or one being dragged."""
def track(out: _T) -> _T:
    """Play `out` at the device's volume from now on; its own `set_volume` keeps working as a share."""
def install(peripherals: Any) -> None:
    """Wrap `peripherals`' `audio_out` so what it opens plays at the device's volume."""
def reset() -> None:
    """Forget the outputs, the wrap and a level not yet saved."""
