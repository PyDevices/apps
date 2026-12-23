# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Serve setup steps at /setup on the board's shared web server."""

__all__ = ("OPEN_S", "serve", "stop", "url")

OPEN_S: int

def serve(port: int | None = None) -> None: ...
def stop() -> None: ...
def url() -> str | None: ...
