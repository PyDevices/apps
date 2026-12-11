# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui.theme: the device's accent colour, and light or dark."""

from collections.abc import Callable

ACCENTS: tuple[tuple[str, int], ...]
DARK: dict[str, int]
LIGHT: dict[str, int]

def accent() -> str:
    """The accent's name: the saved one, or the first of `ACCENTS`."""
def accent_rgb(name: str | None = None) -> int:
    """The colour of the accent called *name*, or of the device's."""
def light() -> bool:
    """Whether the device is in light mode; dark unless light is saved."""
def palette() -> dict[str, int]:
    """The device's palette now: `DARK` or `LIGHT`, with its accent as ``"ACCENT"``."""
def in_use() -> bool:
    """Whether a Shell has put the device's look on, and follows it."""
def screen() -> int:
    """The colour of the screen behind every app now, dark or light."""
def set_accent(name: str) -> str | None:
    """Make *name*, one of `ACCENTS`' names, the device's accent."""
def set_light(on: bool) -> str | None:
    """Put the device in light mode, or dark."""
def on_change(fn: Callable[[], object]) -> None:
    """Call *fn* after the accent or the mode changes."""
