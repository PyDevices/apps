# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The picker: one screen to choose every connection the device has."""

from collections.abc import Collection
from typing import Any


OTHER_ICON: str
GROUP_ICONS: dict[str, str]
GROUP_FIRST: dict[str, tuple[str, ...]]
NOTHING: str
IN_SETTINGS: str
POLL_MS: int

def can_pair_bluetooth(registry: Any) -> bool:
    """Return whether `registry` can find Bluetooth input or audio devices."""

def title(kind: str) -> str:
    """What the picker calls `kind`: "Audio out" for `audio.out`."""
def icon(kind: str) -> str:
    """The icon name of `kind`'s icon: endpointkit's, or `OTHER_ICON` when icons hasn't it."""
def kinds(registry: Any, group: str | None = None) -> list[str]:
    """The kinds `registry` has providers for, in the order endpointkit knows them: every one, or those in `group`, its `GROUP_FIRST` kinds leading."""
def groups(registry: Any) -> list[str]:
    """Connections' groups `registry` has providers in, in their order."""
def group_icon(group: str) -> str:
    """The icon name of `group`'s row."""
def group_summary(registry: Any, group: str) -> str:
    """One line on what `group` uses now, or its kinds' titles when nothing is."""
def summary(registry: Any, kind: str, only: Collection[str] | None = None) -> str:
    """One line on what `kind` uses now, and whose pin it is; `only` names the providers counted."""
def rows(registry: Any, kind: str, only: Collection[str] | None = None, enabled_only: bool = False) -> list[tuple[Any, bool, str]]:
    """Return one ``(endpoint, chosen, detail)`` tuple per found endpoint.

    `chosen` reports the device's saved choice regardless of any app pin.
    `detail` is the endpoint's status and any provider error, or an empty string.
    `only` filters by provider name. `enabled_only` filters out disabled endpoints
    that belong to a device page.
    """
def toggle(registry: Any, kind: str, endpoint_id: str, confirm: bool = False) -> list[str]:
    """What tapping `endpoint_id` does: the new choice for `kind`, made; returns the ids now chosen."""

class Picker:
    """The picker overlay: made hidden, shown by `open`."""

    registry: Any
    kind: str | None
    only: Collection[str] | None
    section: str | None
    group: Any
    asking: Any
    typing: Any | None
    said: str | None
    root: Any
    list: Any
    def __init__(
        self, registry: Any = None, parent: Any = None, poll_ms: int = ..., settings: Any = None, opens: Any = None
    ) -> None: ...
    def is_open(self) -> bool: ...
    def open(self, kind: str | None = None, only: Collection[str] | None = None, device: str | None = None) -> None:
        """Show Devices and groups, a kind's page, or the page for a device id."""
    def open_pairing(self) -> None:
        """Open Bluetooth pairing from Settings. Back returns to Settings."""
    def show_device(self, id: str) -> None:
        """Draw the service ticks for the device with this id."""
    def close(self) -> None:
        """Hide it; the choices made stay made."""
    def tick(self) -> None:
        """Poll the registry and redraw what changed."""
    def show(self, kind: str | None) -> None:
        """Draw one kind's endpoints, or with `kind` None the groups or the chosen group's kinds."""
    def show_group(self, group: str | None) -> None:
        """Draw `group`'s kinds, or the list of groups when None."""
    def go_back(self) -> None:
        """Return to the previous list or close from a Settings kind or a device opened directly."""
    def open_settings(self) -> None:
        """Close the picker and open Settings, from an empty Connections."""
    def choose(self, endpoint_id: str, confirm: bool = False) -> None:
        """Tap `endpoint_id` on the kind on show; a conflict opens a question first."""
