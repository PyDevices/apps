# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Shell: what's around an app, and what it hands each app's scope."""

from collections.abc import Callable, Collection
from typing import Any, Literal

from . import data as data
from applibs.ui.bar import Bar
from .launcher import Launcher
from applibs.ui.picker import Picker
from applibs.ui.quick import QuickSettings
from .scope import AppScope
from .secondscreen import SecondScreen
from applibs.ui.split import Control

ROUND_MARGIN: int
SMALL: int

def is_round() -> bool:
    """Whether the default display is a round panel."""
def is_small() -> bool:
    """Whether the default display is too small for a grid of app tiles."""
def fits_home() -> bool:
    """Whether Home's grid of tiles suits the default display: at least 320 by 240 and not round."""
def round_corner(size: int, d: int, margin: int = ...) -> tuple[int, int]:
    """`(x, y)` of the top left of a `d`-pixel circle at the top right of a round screen `size` pixels across."""

BACKGROUND: int

STOP_MS: int
TV_WAIT_MS: int
DEFER: bool

def apply_theme() -> None:
    """Put the board's look on the default display, once: LVGL's dark theme with teal and amber accents."""
def theme(disp: Any) -> None:
    """Put the board's look on `disp`, another LVGL display such as a TV's."""
def same_display(a: Any, b: Any) -> bool:
    """Whether `a` and `b` are the same LVGL display."""
def board_display() -> Any:
    """The board's own LVGL display, which stays the default while a second screen runs."""
def layer_top() -> Any:
    """The board display's top layer: where the keyboard and the picker open."""

class Shell:
    """The plainest shell: apps get the whole screen, with a Home button in the corner."""

    launcher: Launcher
    home_button: Any
    picker: Picker | None
    quick: QuickSettings | None
    bar: Bar | None
    inputs: bool
    services: list[str]
    def __init__(self, launcher: Launcher, *, data_root: str | None = None, bar: bool = False) -> None: ...
    def make_bar(self) -> Bar:
        """The status bar, made once, with Home on it when there's a home screen."""
    def open_ringing(self) -> None:
        """Bring back a ringing alarm's card, or open Bluetooth Receiver for a ringing call."""
    def page_name(self) -> str:
        """What the page's other tabs call this one: the running app's title, or "Home"."""
    def start_services(self) -> list[str]:
        """Start what the device keeps running for every app, where its setting is on."""
    def connect(self) -> None:
        """Finish what the bar's first frame didn't wait for: connections, keyboards and mice, and services."""
    def when_connected(self, fn: Callable[[], object]) -> None:
        """Call *fn* once `connect` has finished: now, if it has."""
    def make_inputs(self) -> bool:
        """Let keyboards and mice on the USB host port and over Bluetooth type and point; True when either is there."""
    def bar_mode(self, scope: AppScope) -> str:
        """What the app's `app.json` asks for: "shell", "own" or "none"."""
    def home_title(self) -> str | None:
        """What the bar says on the home screen: None for the Home icon, or text."""
    def make_home_button(self) -> Any:
        """The Home button, made once: an LVGL object, or None for no button."""
    def open_picker(self, kind: str | None = None, only: Collection[str] | None = None) -> Picker:
        """Open the picker over the running app, at `kind`'s page or the list of groups; `only` names the providers listed."""
    def open_quick(self) -> QuickSettings:
        """Drop quick settings down from the bar, or put them away when they're open."""
    def open_for(self, kind: str, endpoint: Any) -> bool:
        """Open the app that shows `endpoint`, just chosen under `kind`, unless an open app already uses it."""
    def prepare(self, scope: AppScope) -> None:
        """Fill `scope` before the app's `main` runs: its `root`, `size` and `rect`."""
    def make_root(self, scope: AppScope) -> Any:
        """The LVGL object the app builds on: a screen, or with the bar showing, the area below it."""
    def bar_area(self, screen: Any) -> Any:
        """A plain area of `screen` below the bar, which grows to the whole screen while the bar hides."""
    def measure(self, scope: AppScope) -> None:
        """Set `scope.size` and `scope.rect` from `scope.root`."""
    def built(self, scope: AppScope) -> None:
        """After the app's `main` has run: the board's display is the default again."""
    def second_screen(self, scope: AppScope) -> SecondScreen | None:
        """The second screen the app opens on in Cast only or Split, or None to stay on the board."""
    def wait_for(self, name: str, go: Callable[[], object]) -> bool:
        """At boot, hold app *name* back until the second screen it opens on is sending, then call *go*; False when there's nothing to wait for."""
    def cast_card(self, scope: AppScope, tv: SecondScreen, root: Any) -> Any:
        """The board's card while the app is on the TV: Stop goes Home, then stops the cast."""
    def split_room(self, scope: AppScope, tv: SecondScreen, root: Any) -> Any:
        """In Split, the room on `root` the app's controller fills: all of it."""
    def control(self, scope: AppScope, tv: SecondScreen, room: Any) -> Control:
        """Make the app's controller in Split, `scope.control`, on `room`."""

# -- the board's shell

TOUCH_MS: int
launcher: Launcher | None
ui: Any
boot_presses: int
CAP_ROW: int
CAP_HOME_W: int
TITLE_MIN: int

class TouchLauncher(Launcher):
    """applibs.app's launcher, keeping the last switches."""

    history: list[tuple[str, str, int | None, int | None]]
    def __init__(self, *args: Any, **kw: Any) -> None: ...
    def switch(self, name: str) -> Literal["start", "switch", "restart"]: ...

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
