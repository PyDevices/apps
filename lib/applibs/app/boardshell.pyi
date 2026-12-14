# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.boardshell -- the board's shells, and its launcher."""

from collections.abc import Callable
from typing import Any, Literal

from .launcher import Launcher
from .scope import AppScope
from .shell import Shell

# -- the board's shell

TOUCH_MS: int
launcher: Launcher | None
boot_presses: int
CAP_ROW: int
CAP_HOME_W: int
TITLE_MIN: int

class TouchLauncher(Launcher):
    """applibs.app's launcher, keeping the last switches."""

    history: list[tuple[str, str, int | None, int | None]]
    def __init__(self, *args: Any, **kw: Any) -> None: ...
    def switch(self, name: str, *, at: str | None = None) -> Literal["start", "switch", "restart"] | None: ...

class TouchShell(Shell):
    """The board's look: the status bar, a header with the app's title and a status line, and BOOT going home."""

    boot_pin: Any
    def __init__(self, launcher: Launcher, *, data_root: str | None = None, bar: bool = True) -> None: ...
    def make_home_button(self) -> Any: ...
    def lend_boot(self) -> Callable[[], None]:
        """Hand the BOOT button to the running app until the returned function is called."""
    def make_root(self, scope: AppScope) -> Any: ...

def round_row(size: int, y: int, margin: int | None = None) -> tuple[int, int]:
    """Where a row `y` pixels down a round screen starts and ends, inside the circle."""
def go(name: str) -> None:
    """Switch to app `name` after the current callback."""
def redraw_home_button() -> None:
    """Have LVGL redraw the Home button."""
def covered(x: int, y: int, w: int, h: int) -> bool:
    """Whether something on LVGL's top layer shows over the panel rectangle `x`, `y`, `w`, `h`."""
def quiet_app_timers(app: Any) -> None:
    """Stop the App's own service and refresh timers."""
def touch_period(scope: AppScope, ms: int) -> None:
    """Have LVGL read the touch panel every `ms` while app `scope` is open."""
def heap_text() -> str: ...
def audit() -> dict[str, Any]:
    """What the apps share and must leave as they found it."""

# -- the desk's shell

def is_awake(hour: int, weekday: int, awake: tuple[int, int] | None, weekends: bool) -> bool:
    """Return True when the screen belongs on at this time."""
def tune_touch(indev: Any) -> None:
    """Make a one-finger swipe easy on `indev`."""

class DeskShell(Shell):
    """Give each app the whole screen, with no buttons around it."""

    apps: tuple[str, ...]
    awake: tuple[int, int] | None
    weekends: bool
    idle_ms: int
    def __init__(
        self,
        launcher: Launcher,
        apps: tuple[str, ...],
        *,
        awake: tuple[int, int] | None,
        weekends: bool,
        idle_ms: int,
    ) -> None: ...
    def make_root(self, scope: Any) -> Any: ...
