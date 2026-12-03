# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Mount a board's SD card or USB flash drive from the picker, under Storage."""

from collections.abc import Callable
from typing import Any

import endpointkit

RESCAN_MS: int

class Places(endpointkit.Provider):
    """A board's flash, SD card and USB flash drive, under ``storage``."""

    card: bool
    drive: Callable[[], bool]
    rescan_ms: int
    mounts: dict[str, Any]
    def __init__(self, card: bool | None = None, drive: Callable[[], bool] | None = None,
                 rescan_ms: int | None = None) -> None: ...
    def scan(self) -> list[endpointkit.Endpoint]: ...
    def poll(self) -> list[endpointkit.Endpoint] | None: ...
    def apply(self, endpoint: endpointkit.Endpoint, chosen: bool) -> None: ...
    def stop(self) -> None: ...

def register(registry: endpointkit.Registry | None = None) -> Places | None:
    """List the board's places under ``storage``, once; later calls return the same provider."""
