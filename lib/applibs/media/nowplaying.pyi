# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A player's now-playing screen: the cover, the track, the transport and the volume."""
from typing import Any, Callable, Sequence

from applibs.ui.controls.bars import SpectrumBars
from applibs.ui.controls.ring_button import RingButton

BG: int
TEXT: int
SUB: int
MUTED: int
LINE: int
TEAL: int
F_HUGE: Any
F_TITLE: Any
F_BIG: Any
F_MID: Any
F_BODY: Any
F_SMALL: Any
F_TINY: Any
MODE_ICON: int
MODE_HIT: int
WIDE: tuple[int, int]
COLUMN: int
SMALL: tuple[int, int]
ROUND_MARGIN: int
CAP: int
MIN_COVER: int
SWITCH_ROOM: tuple[int, int]
METRICS: dict[str, tuple[int, int, int, int, int]]

def clock(ms: int) -> str:
    """``m:ss``, or ``h:mm:ss`` for an hour or more."""
def mix(a: int, b: int, t: float) -> int:
    """``0xRRGGBB`` `t` of the way from `a` to `b`."""
def accent_of(pixels: Any, w: int, h: int) -> int:
    """A colour for the screen from a cover's RGB565 `pixels`."""
def plain(obj: Any) -> Any:
    """`obj` with LVGL's theme styles taken off: no scrolling, no clicks."""
def box(parent: Any, x: int, y: int, w: int, h: int) -> Any:
    """A plain `lv.obj` at `x`, `y` in `parent`, `w` x `h`."""
def label(parent: Any, font: Any, rgb: int, space: int = 0) -> Any:
    """An empty label in `font` and colour `rgb`."""
def style_label(lbl: Any, font: Any, rgb: int, space: int = 0) -> None: ...
def show(obj: Any, on: bool) -> None:
    """Show `obj`, or hide it."""

class Layout:
    """Where everything goes in an app area `w` x `h` pixels."""

    w: int
    h: int
    round: bool
    switch: bool
    kind: str
    size: str
    m: int
    mode_rows: int
    fonts: tuple[Any, Any, Any, Any]
    title_lines: int
    ring: int
    play: int
    gap: int
    extras: bool
    eyebrow: bool
    center: bool
    switch_at: Any
    switch_icon: bool
    switch_h: int
    bottom: int
    codec: bool
    times: bool
    home: tuple[int, int, int]
    cover: tuple[int, int, int]
    small: tuple[int, int, int] | None
    bars: tuple[int, int, int, int] | None
    source: tuple[int, int, int] | None
    text: tuple[int, int, int, int]
    progress: tuple[int, int, int]
    transport: tuple[int, int]
    volume: tuple[int, int, int, int, int]
    modes: tuple[int, int]
    def __init__(self, w: int, h: int, switch: bool = False, round_: bool = False) -> None: ...

class NowPlaying:
    """The now-playing screen in `root`, laid out by `lay` (a `Layout`)."""

    root: Any
    lay: Layout
    on: dict[str, Callable[..., Any]]
    accent: int
    keep: dict[str, Any]
    cover_box: Any
    art: Any
    note: Any
    edge: Any
    src_root: Any
    src_mark: Any
    src_name: Any
    src_room: int
    text: Any
    eyebrow: Any
    title: Any
    title_font: Any
    artist: Any
    album: Any
    meta: Any
    hint: Any
    track: Any
    fill: Any
    head: Any
    t_pos: Any
    t_len: Any
    codec: Any
    prev: RingButton
    play: RingButton
    next: RingButton
    vol_mark: Any
    vol: Any
    bars: SpectrumBars
    bars_on: bool
    def __init__(
        self,
        root: Any,
        lay: Layout,
        on: dict[str, Callable[..., Any]],
        mark: str = 'bluetooth',
        bands: int = 12,
        volume_max: int = 127,
    ) -> None: ...
    def move_cover(self, x: int, y: int, s: int) -> None:
        """Put the cover at `x`, `y`, `s` pixels square."""
    def set_accent(self, rgb: int) -> None:
        """Take `rgb` as the screen's colour: from the cover, or the default."""
    def show_eyebrow(self, word: str) -> None:
        """`word` over the title, such as NOW PLAYING, or nothing for ``""``."""
    def show_playing(self, playing: bool) -> None:
        """The middle button: pause while `playing`, else play."""
    def show_position(self, pos: int | None, length: int) -> None:
        """`pos` of `length` milliseconds on the progress line."""
    def show_volume(self, v: int) -> None:
        """The slider at `v`, unless a finger is on it."""
    def show_cover(self, pixels: Any, w: int, h: int) -> None:
        """Show the cover, RGB565 `pixels` of `w` x `h`, or None for none."""
    def set_bars(self, on: bool) -> None:
        """Give the spectrum room under a smaller cover while `on` and a track shows."""
    def show_levels(self, levels: Sequence[float]) -> None:
        """Move the spectrum's bars toward `levels`, 0 to 1."""
