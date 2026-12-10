# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""REPL and files over Bluetooth: reach the board with no network or cable."""

from typing import Any

from applibs.app import services

class BleRepl(services.Service):
    """The REPL and files over Bluetooth LE, while it's on."""

    server: Any
    def __init__(self, app: Any, settings: dict[str, Any]) -> None: ...
