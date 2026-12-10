# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Services: what the device keeps running for whatever app is open, or for none."""

from typing import Any, Callable

FILE: str
PAGE_KEY: str
KNOWN: dict[str, tuple[str, str]]
ON_BY_DEFAULT: list[str]
left_out: dict[str, str]

class Service:
    """A thing the device runs beside the apps."""

    name: str
    title: str
    page: str
    defaults: dict[str, Any]
    about: str
    options: tuple[tuple[str, str], ...]
    choices: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...]
    app: Any
    settings: dict[str, Any]
    users: list[str]
    running: bool
    held: int
    def __init__(self, app: Any, settings: dict[str, Any]) -> None: ...
    @classmethod
    def available(cls) -> bool:
        """Whether this device can run it at all: False hides it in Settings."""
    def start(self) -> None:
        """Start: list its endpoints, and whatever it needs at once."""
    def stop(self) -> None:
        """Stop and give everything back. Its timers end here."""
    def shed(self) -> bool:
        """Give back what it can now, without stopping."""
    def changed(self, key: str, value: Any) -> None:
        """One of its settings changed while it runs."""
    def use(self, user: str) -> Service:
        """Count *user* as using it; returns the service."""
    def release(self, user: str) -> None:
        """*user* is done with it. Its listeners go with it."""
    def listen(self, user: str, callback: Callable[[str, Any], None]) -> None:
        """Call ``callback(event, value)`` when something changes."""
    def tell(self, event: str, value: Any = None) -> None:
        """Call every listener with *event* and *value*."""
    def every(self, ms: int, callback: Callable[[Any], None]) -> Any:
        """A timer on the App, ended by `stop`."""
    def after(self, ms: int, callback: Callable[[Any], None]) -> Any:
        """A one-shot timer on the App, ended by `stop` if it hasn't fired."""
    def set(self, key: str, value: Any) -> None:
        """Change one of its settings, save it, and act on it."""

def register(name: str, module: str, cls: str = "Service", on: bool = False) -> None:
    """Let the device run a service of your own, running until it's turned off when *on*."""
def boot(app: Any, storage: Any = None, names: tuple[str, ...] | list[str] | None = None) -> list[str]:
    """Start every service whose setting is on."""
def ready() -> bool:
    """Whether `boot` has run, so a service can start."""
def known() -> list[str]:
    """The names of the services this device can run."""
def service_class(name: str) -> type[Service]:
    """The `Service` class for *name*, imported now."""
def available(name: str) -> bool:
    """Whether this device can run *name*."""
def settings(name: str) -> dict[str, Any]:
    """*name*'s settings: its defaults, then what was saved."""
def enabled(name: str) -> bool:
    """Whether *name* is on."""
def get(name: str) -> Service | None:
    """The running service *name*, or None while it's off."""
def enable(name: str, on: bool = True) -> Service | None:
    """Turn *name* on or off, save that, and start or stop it."""
def set_setting(name: str, key: str, value: Any) -> None:
    """Save one of *name*'s settings and act on it."""
def start(name: str) -> Service:
    """Start *name* now, whatever its setting."""
def stop(name: str) -> None:
    """Stop *name* if it runs."""
def take_radio(radio: str, user: str, was_on: bool) -> None:
    """Count the service *user* among those using *radio*."""
def give_radio(radio: str, user: str, was_on: bool = True) -> bool:
    """The service *user* is done with *radio*: True when the caller should turn it off."""
def shed() -> bool:
    """Ask every running service to give back what it can."""
def held() -> int:
    """Bytes of heap the running services hold on purpose."""
def subscribe(callback: Callable[[str], None]) -> Callable[[str], None]:
    """Call ``callback(name)`` when a service turns on or off, or a setting changes."""
def unsubscribe(callback: Callable[[str], None]) -> None:
    """Stop calling *callback*."""
