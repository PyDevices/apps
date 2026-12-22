# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Share setup steps and their current state between a screen and a web page."""

from collections.abc import Callable, Iterable
from typing import Any, Protocol, TypedDict

from . import steps as steps

class Field:
    id: str
    label: str
    kind: str
    value: Any
    choices: Any
    web_only: bool
    def __init__(
        self, id: str, label: str, kind: str = "text", value: Any = None,
        choices: Any = None, web_only: bool = False,
    ) -> None: ...

class Step:
    id: str
    title: str
    fields: Callable[[], list[Field]]
    apply: Callable[[dict[str, Any]], Result]
    done: Callable[[], bool]
    available: Callable[[], bool]
    def __init__(
        self, id: str, title: str, *, fields: Callable[[], list[Field]],
        apply: Callable[[dict[str, Any]], Result], done: Callable[[], bool],
        available: Callable[[], bool] = ...,
    ) -> None: ...

class Result:
    ok: bool
    message: str
    wait: bool
    then: Callable[[], Result] | None
    def __init__(
        self, ok: bool = True, message: str = "", *, wait: bool = False,
        then: Callable[[], Result] | None = None,
    ) -> None: ...

class _StepState(TypedDict):
    id: str
    title: str
    fields: list[Field]
    done: bool
    skipped: bool
    busy: bool

class _Catalog(Protocol):
    @property
    def names(self) -> Iterable[str]: ...
    def is_script(self, name: str) -> bool: ...
    def module(self, name: str) -> str | None: ...

def register(step: Step) -> None: ...
def unregister(id: str) -> None: ...
def snapshot() -> list[_StepState]: ...
def pending() -> bool: ...
def skip(id: str) -> None: ...
def submit(id: str, values: dict[str, Any]) -> Result: ...
def discover(launcher: _Catalog) -> None: ...
