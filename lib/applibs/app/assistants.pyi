# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The assistant servers this device knows, one list for every app that talks to one."""

from typing import Any

FILE: str
NAME: str
FIELDS: tuple[tuple[str, type], ...]
HUEY_WAS: dict[str, Any]
BACKLINE_WAS: dict[str, Any]

class AssistantError(ValueError):
    """No assistant server is chosen, the chosen one lacks what's needed, or the file is wrong; says which."""

class Servers:
    """The servers in ``assistants.json``, as endpoints of ``assistant``; scanning reads the file again."""

    kind: str
    name: str
    root: str | None
    trouble: str | None
    def __init__(self, root: str | None = None) -> None: ...
    def scan(self) -> list[Any]: ...

def path(root: str | None = None) -> str:
    """Where the servers are kept: ``assistants.json`` in `root`, the data root when None."""
def check(given: Any, where: str) -> list[dict[str, Any]]:
    """The servers in `given`, the file's JSON, held to the file's shape."""
def load(root: str | None = None) -> list[dict[str, Any]]:
    """The servers in ``assistants.json``; made from the apps' old settings first when missing."""
def write(servers: list[dict[str, Any]], root: str | None = None) -> None:
    """Write `servers` to ``assistants.json``, one server to a line."""
def entries(servers: list[dict[str, Any]]) -> list[tuple[str, str, dict[str, Any]]]:
    """``(local_id, label, caps)`` for each of `servers`."""
def register(registry: Any = None, root: str | None = None) -> Servers | None:
    """List the servers in `registry` under ``assistant``; once."""
def chosen(needs: tuple[str, ...] = (), registry: Any = None, root: str | None = None) -> dict[str, Any]:
    """The assistant server chosen in the picker, as a dict; raises `AssistantError` when there's none to use."""
def migrate(root: str | None = None) -> list[dict[str, Any]]:
    """Make ``assistants.json`` from Huey's and Backline's old server settings, once."""
