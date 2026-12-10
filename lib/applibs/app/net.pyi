# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.net: sockets, HTTP and the clock, with the same calls on every Python."""

from typing import Any, Callable

CIRCUITPYTHON: bool
BROWSER: bool
NTP_HOST: str

def sockets() -> Any:
    """The `socket` module, or on CircuitPython a `socketpool.SocketPool` on `wifi.radio`."""
def recv(sock: Any, size: int) -> bytes:
    """Up to `size` bytes from `sock`, `b""` when the other end has closed."""
def requests() -> Any:
    """An HTTP client with the calls of `requests`.

    Raises:
        ImportError: The client isn't installed.
    """
def sets_clock() -> bool:
    """True where this program keeps the clock (a board), False on a desktop."""
def local_time() -> tuple[int, ...]:
    """The local time as a `time.localtime`-style tuple, from the source set with `set_local_time`."""
def set_local_time(source: Callable[[], tuple[int, ...]]) -> None:
    """Have `local_time` read from `source`, a function returning a `time.localtime`-style tuple."""
HOUR24_KEY: str

def hour24() -> bool:
    """Whether the clock reads 24-hour (`14:05`) rather than 12-hour (`2:05 PM`), the default."""
def set_hour24(on: bool) -> None:
    """Have the clock read 24-hour when `on`, 12-hour otherwise, kept in the data root's `settings.json`."""
def clock_text(hour: int, minute: int, ampm: bool = True, second: int | None = None) -> str:
    """`hour` and `minute` as the clock reads them: `2:05 PM` (`2:05` without `ampm`), or `14:05` with `hour24` on; with a `second`, `2:05:09 PM` or `14:05:09`."""
def set_clock(year: int, month: int, day: int, hour: int, minute: int, second: int) -> None:
    """Set the board's clock to a UTC time.

    Raises:
        OSError: This is a desktop.
    """
def ntp(timeout: int = 3) -> None:
    """Set the board's clock from NTP. It blocks: call it from a worker.

    Raises:
        OSError: No answer within `timeout` seconds, or this is a desktop.
    """
