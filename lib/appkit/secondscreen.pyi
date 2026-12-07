# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The second screen: a TV or other receiver that keeps showing, whatever app is open."""

from typing import Any, Callable

from endpointkit import Provider

from . import services

WIDTH: int
HEIGHT: int
FPS: int
BITRATE: int
KIND: str
MIRROR: str
CAST: str
SPLIT: str
WIRED: str
MODES: tuple[tuple[str, str], ...]
CLOCK_MS: int
BACKGROUND: int
LEFT_MS: int

class Wired(Provider):
    """The displays wired to the device, as ``cast.target`` endpoints: a second window, a board's ``second_display``."""

    def __init__(self) -> None: ...
    def scan(self) -> list[Any]: ...

class SecondScreen(services.Service):
    """The second screen service: the Shell and Cast take it with ``services.get("secondscreen")``."""

    target: Any
    sink: Any
    display: Any
    home: Any
    status: str
    @property
    def mode(self) -> str:
        """``"mirror"``, ``"cast"`` (Cast only) or ``"split"``."""
    @staticmethod
    def sends_to(ep: Any) -> bool:
        """Whether the second screen shows on the ``cast.target`` *ep*: a wired display, or a receiver it streams to."""
    def stop_casting(self) -> None:
        """Stop sending: nothing is chosen under Cast to any more. The service stays on."""
    def stats(self) -> dict[str, Any]:
        """The stream's counters, or {} while nothing is sending."""
    def show_home(self) -> None:
        """Show the TV's own screen, before an app's screens on the TV go."""
    def board(self) -> Any:
        """The board's own LVGL display."""
    def card(self, parent: Any, title: str, on_stop: Callable[[], object]) -> Any:
        """The board's card in Cast only: what's casting, Stop, and a Roku's volume."""
    def volume(self, step: int) -> None:
        """Turn the receiver's volume up (*step* 1) or down (-1): a Roku's own."""
