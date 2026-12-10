# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Wi-Fi setup over Bluetooth while the board has no network."""

STEP_MS: int
joined_ip: str | None

def possible() -> bool:
    """True where the board can offer Improv: MicroPython, Bluetooth LE and ``bledev.improv``."""
def running() -> bool:
    """True while the board offers Improv."""
def start() -> bool:
    """Offer Improv now, unless it already is or something else holds Bluetooth LE."""
def start_soon() -> bool:
    """Offer Improv from applibs.app's loop at its next turn, for a caller in a timer."""
def stop() -> None:
    """Stop offering Improv, and give Bluetooth LE back."""
