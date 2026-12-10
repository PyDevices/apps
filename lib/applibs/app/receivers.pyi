# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the screens on the network that take a cast, for the second screen."""

from typing import Any, Callable, Iterable

MICE: int
BATCH: int
WAIT_MS: int
STEP_MS: int
ask: Callable[[str], bool] | None

def roku_name(host: str) -> str | None:
    """The name the Roku at *host* was given in its settings, or None when *host* isn't a Roku."""
def announced() -> list[dict[str, Any]]:
    """The receivers that answer an mDNS browse for ``_display._tcp``, named."""
def netbios_name(host: str, ms: int = 1200, tries: int = 2) -> str | None:
    """A Windows PC's own name, from a NetBIOS node-status query, or None."""
def name(host: str) -> dict[str, Any] | None:
    """The receiver at *host*, named, or None when it's one not to ask."""

class Knock:
    """Knock on Miracast's port at each of *hosts*, a few at a time, without waiting."""

    hosts: list[str]
    next: int
    open: dict[int, Any]
    poll: Any
    def __init__(self, hosts: Iterable[str]) -> None: ...
    @property
    def done(self) -> bool: ...
    def step(self) -> list[str]:
        """Open sockets up to BATCH, and return the hosts that answered since."""
    def close(self) -> None: ...

def subnet_hosts(skip: Iterable[str] = ()) -> list[str]:
    """Every other address on this board's /24, in order."""
def chosen_hosts(registry: Any = None, kind: str = "cast.target") -> list[str]:
    """The addresses of the receivers chosen under Cast to, found or not."""

class Search:
    """Look for receivers, and hand each one found to *found*."""

    seen: list[str]
    closed: bool
    looking: bool
    def __init__(
        self,
        found: Callable[[list[dict[str, Any]]], object],
        every: Callable[..., Any],
        hosts: Iterable[str] = (),
        sweep: bool = True,
        done: Callable[[], object] | None = None,
    ) -> None: ...
    def close(self) -> None:
        """Stop looking; nothing more is handed on."""

def add(found: list[dict[str, Any]]) -> None:
    """List the receivers *found* under Cast to, in castdisplay's list of what this board's encoder sends to."""
