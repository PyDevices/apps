# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How bright the screen is, on a board that can dim it."""

LOW: int
FULL: int

def can_dim() -> bool:
    """Whether this board's backlight takes levels between off and full."""
def level() -> int:
    """The saved level, `LOW` to `FULL`; `FULL` when none is saved."""
def set_level(pct: int, save: bool = True) -> str | None:
    """Put the screen at `pct` percent now and, with `save`, from every start after."""
def apply() -> None:
    """Put the saved level on the screen, where the board can dim."""
def lit(on: bool) -> None:
    """Put the screen out, or back on at the saved level."""
