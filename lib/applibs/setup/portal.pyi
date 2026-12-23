# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open Setup on a phone through the board's password-protected hotspot."""

__all__ = ("hint", "start", "stop")


def hint(url: str) -> str | None: ...
def start() -> str: ...
def stop() -> None: ...
