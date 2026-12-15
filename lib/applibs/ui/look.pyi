# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The board's look, and the few widgets its apps build from."""

from typing import Any, Callable

from applibs.app.scope import AppScope

HEADER: int
HOME_W: int
CAP_BOTTOM: int
font: Any
small: Any
tiny: Any
big: Any
huge: Any
BG: Any
PANEL: Any
KEY: Any
ACCENT: Any
WARN: Any
BAD: Any
GOOD: Any
MUTED: Any
CARD: Any
LINE: Any
TEXT: Any
WHITE: Any

DARK: dict[str, int]
LIGHT: dict[str, int]

def refresh(palette: dict[str, int] | None = None) -> None:
    """Draw from *palette* from now on; None takes the device's look, or `DARK` in the first accent."""
def ink(color: Any) -> Any:
    """The text colour that reads on *color*: white, or dark ink on a light colour."""
def apply_theme() -> None:
    """The dark theme in the board's colours, on the default display, for a program that draws without a `Shell`."""
def plain(obj: Any) -> Any:
    """`obj` with no style of its own and no scrolling: a bare area."""
def status(scope: AppScope) -> Any:
    """The app's status line label."""
def missing(scope: AppScope, short: str, text: str) -> Any:
    """Say an app can't run here: `short` on the status line and `text` in the middle."""
BROWSERS: tuple[str, ...]
def need_sockets(scope: AppScope, title: str) -> bool:
    """True where this Python can open network sockets; elsewhere app `title` says so on screen."""
def hide_button(scope: AppScope, reason: str, below: Any) -> Any:
    """A Hide from Home button under `below`, when there's a home screen; else None."""
def label(parent: Any, text: str = "", font: Any = None, color: Any = None) -> Any: ...
def compact(scope: AppScope) -> bool:
    """Whether the app's area is small or round, where text goes in one column, in smaller fonts."""
def round_area(scope: AppScope, top: int = 0) -> tuple[int, int, int, int]:
    """A centred column inside a round display, as ``(x, y, width, height)`` in the app's coordinates."""
def column(scope: AppScope, y: int = 0, h: int | None = None, scroll: bool = False) -> Any:
    """A bare area across the app's area that stacks what is put in it top to bottom."""
def line(col: Any, text: str = "", font: Any = None, color: Any = None) -> Any:
    """A label in `col` as wide as it, wrapping its text."""
def button(
    parent: Any,
    text: str,
    cb: Callable[[], Any],
    w: int | None = None,
    h: int | None = None,
    font: Any = None,
    color: Any = None,
) -> tuple[Any, Any]:
    """A button that calls `cb()` when tapped. Returns `(button, label)`."""
def hold_button(
    parent: Any,
    text: str,
    on_change: Callable[[bool], Any],
    w: int | None = None,
    h: int | None = None,
    font: Any = None,
    color: Any = None,
) -> tuple[Any, Any]:
    """A button held rather than tapped: `on_change(True)` on press, `on_change(False)` on release."""
def at_bottom(scope: AppScope, obj: Any) -> int:
    """Put a button at the bottom of the app's area, as suits the screen; the y of its top."""
def box(parent: Any, x: int, y: int, w: int, h: int, color: Any = None) -> Any:
    """A plain rectangle (a card or a panel) at a fixed place."""
def frame(parent: Any, x: int, y: int, w: int, h: int) -> Any:
    """A thin border round a picture drawn straight into the framebuffer."""
def rgb565_image(img: Any, pixels: bytearray | bytes, w: int, h: int, keep: dict[int, Any]) -> None:
    """Show `pixels` (RGB565, `w` x `h`) in LVGL image `img`; `keep` holds the buffer for as long as it shows."""
def decode_jpeg(data: bytes | bytearray | memoryview, max_w: int, max_h: int | None = None) -> tuple[bytearray, int, int]:
    """`(pixels, w, h)`: JPEG `data` decoded to RGB565, scaled down by halves to fit."""
