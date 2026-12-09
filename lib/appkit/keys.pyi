# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Keys: one keyboard input for every keyboard, and one on-screen keyboard."""

from typing import Any, Callable

KEYBOARD_PCT: int

def hid_char(usage: int, modifiers: int = 0) -> str | int | None:
    """What a HID keyboard `usage` types: a character, an LVGL key code, or None."""
def indev() -> Any:
    """The keypad input that `push` feeds, made the first time."""
def push(key: str | int) -> None:
    """Type `key` into whatever has focus; a real keyboard typing closes the on-screen one."""
def adopt(i: Any) -> None:
    """Give a keypad or encoder made while an overlay has the keys to that overlay."""
def hid_key(usage: int, modifiers: int = 0) -> str | int | None:
    """`push` what a HID keyboard's key down types; returns it, or None."""
def focus(group: Any) -> None:
    """Send every keypad and encoder to `group` until `release` gives it up."""
def release(group: Any) -> None:
    """Give the keypads and encoders up: to the overlay below, or back to their own groups."""
def focused_group() -> Any:
    """The group keys go to now: the newest `focus`, or LVGL's default."""
FOCUS_RING: int
TURN_RING: int

def join(obj: Any, ring: bool = True) -> Any:
    """Put `obj`, a plain object made a control, in the focus group a knob moves through; returns `obj`."""
def leave(obj: Any) -> None:
    """Take `obj` out of its focus group."""
def by_knob() -> bool:
    """True when the input LVGL is handling now is a knob, a wheel or a keypad, not a pointer."""
def turns(obj: Any, on_turn: Callable[[int], object], on_end: Callable[[], object] | None = None) -> Any:
    """Let a knob press start and end turning `obj`, calling `on_turn(1)` or `on_turn(-1)` a notch."""
def keyboard() -> Any:
    """The on-screen keyboard on the board's top layer, made hidden the first time."""
def is_shown() -> bool: ...
def room(obj: Any) -> None:
    """Open the keyboard over `obj`, on the board's screen, for a field on another display; None for the bottom."""
def show(field: Any) -> None:
    """Open the on-screen keyboard on `field`, an `lv.textarea`."""
def hide() -> None:
    """Close the on-screen keyboard, if it's open."""
def attach(field: Any) -> Any:
    """Open the on-screen keyboard when `field` is focused or tapped; returns `field`."""
