# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Share a hotspot: the board runs a Wi-Fi network of its own."""

from typing import Any

from .services import Service

class Hotspot(Service):
    """The Share a hotspot service."""

    address: str | None
    def restart(self) -> None:
        """Start the hotspot again, with the name and password kept now."""
    def status(self) -> dict[str, Any]:
        """``wifi_manager.hotspot_status()``: on, address, joined, station."""

def details() -> dict[str, str] | None:
    """The hotspot's name and password, as phones see them, or None where
    the device can't share one."""
def keep(name: str, password: str) -> str:
    """Keep a new name and password, and start a running hotspot again with
    them. Returns what to tell the user."""
