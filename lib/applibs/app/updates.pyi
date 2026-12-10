# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Which libraries and apps on this board have a newer release, kept with when it was asked."""

FILE: str

def pre() -> bool:
    """Whether pre-releases are offered: Settings' `"updates_pre"`."""
def set_pre(on: bool) -> None:
    """Offer pre-releases from now on, or stop."""
def check(pre_releases: bool | None = None) -> list[tuple[str, str, str, bool]]:
    """Ask the indexes which packages have a newer release, and keep the answer."""
def cached() -> dict | None:
    """The last answer `check` kept, without going online."""
def drop(names: list[str]) -> None:
    """Take `names` off the kept answer, once they've been updated."""
