# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open Setup on a phone through the board's password-protected hotspot."""

__all__ = ("start", "stop")


def start() -> str: ...
def stop() -> None: ...
