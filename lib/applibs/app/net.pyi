# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.net: sockets and HTTP, with the same calls on every Python."""

from typing import Any

CIRCUITPYTHON: bool
BROWSER: bool

def sockets() -> Any:
    """The `socket` module, or on CircuitPython a `socketpool.SocketPool` on `wifi.radio`."""
def recv(sock: Any, size: int) -> bytes:
    """Up to `size` bytes from `sock`, `b""` when the other end has closed."""
def requests() -> Any:
    """An HTTP client with the calls of `requests`.

    Raises:
        ImportError: The client isn't installed.
    """
