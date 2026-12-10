# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Pick one of a list from a wheel: items on an arc, the middle one large."""

from typing import Any, Callable

def arc(r: int, dy: int) -> int:
    """How far left an item *dy* pixels from the middle sits on an arc of radius *r*."""

class Wheel:
    """A wheel of *count* items on *parent*, *w* by *h*; each item is filled in by ``make(item, i)``."""

    count: int
    on_open: Callable[[int], Any] | None
    on_select: Callable[[int], Any] | None
    selected: int
    target: int | None
    w: int
    h: int
    slot: int
    cont: Any
    items: list[Any]
    def __init__(self, parent: Any, w: int, h: int, count: int, make: Callable[[Any, int], Any],
                 on_open: Callable[[int], Any] | None = None, slot: int | None = None, pad: int = 0,
                 bare: bool = True) -> None: ...
    def start(self, at: int = 0) -> None:
        """Lay the items out with *at* in the middle."""
    def middle(self) -> int:
        """The index of the item nearest the middle, or -1 with none."""
    def arrange(self) -> None:
        """Place every item for where the wheel has scrolled to."""
    def place(self, i: int, dy: int, middle: bool) -> None:
        """Draw item *i*, *dy* pixels from the middle. For a subclass."""
    def selected_changed(self, i: int) -> None:
        """Item *i* came to the middle. For a subclass."""
    def settled(self, i: int) -> None:
        """The wheel stopped with item *i* in the middle. For a subclass."""
    def show(self, i: int, anim: bool = True) -> None:
        """Bring item *i* to the middle."""
    def turn(self, n: int) -> None:
        """Turn the wheel *n* items."""
    def open(self, i: int) -> None:
        """Open item *i*: call ``on_open``."""

class AppWheel(Wheel):
    """Watch's wheel of apps: a disc in each app's colour with its icon."""

    ICON: int
    apps: list[tuple[str, str, str, str, int]]
    big: int
    small_d: int
    r: int
    col: int
    discs: list[Any]
    icons: list[Any]
    def __init__(self, parent: Any, w: int, h: int, apps: list[tuple[str, str, str, str, int]],
                 on_open: Callable[[str], Any], at: int = 0, text: Any = None, muted: Any = None,
                 font: Any = None, small: Any = None) -> None: ...
