# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A player's icons, drawn once by svgio and kept as LVGL images."""
from typing import Any

SVG: dict[str, str]
SYMBOL: dict[str, str]

def image(name: str, px: int) -> Any:
    """The LVGL image source for icon `name`, `px` pixels square."""
def tinted(parent: Any, name: str, px: int, color: Any) -> Any:
    """An `lv.image` of icon `name` in `color` on `parent`."""
def tint(img: Any, color: Any) -> None: ...
def forget() -> None:
    """Let every drawn icon go, when the app closes."""
