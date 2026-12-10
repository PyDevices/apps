# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Alarms: the device's alarm clock, ringing over whatever app is open."""

from typing import Any

from .chimes import Chimes
from applibs.app.services import Service

SNOOZE_S: int
CATCH_UP_S: int
RING_S: int
RISE_S: int
CHIME_MS: int
TICK_MS: int
ZONE_WAIT_MS: int
QUIET: float
LOUDNESS: dict[str, float]
RATE: int
CODEC_VOLUME: int
DAYS: tuple[str, ...]
FIRST_YEAR: int
NAME: str

def days_from_civil(y: int, m: int, d: int) -> int:
    """Days from 1970-01-01 to the date *y*-*m*-*d*."""
def stamp(t: tuple[int, ...]) -> int:
    """A ``time.localtime``-style tuple as seconds of local wall-clock time since 1970."""
def weekday(day: int) -> int:
    """The weekday of *day* (days since 1970), Monday 0."""
def clock_text(hour: int, minute: int) -> str:
    """An alarm's time as the status bar shows the time: `7:30 AM`, or `07:30` with the 24-hour clock on."""
def days_text(days: list[int] | tuple[int, ...] | None) -> str:
    """What an alarm's repeat days read as: "Once", "Every day", "Weekdays", "Weekends", or the days."""
def local_now(zone: int | None = None) -> int | None:
    """The local time as a stamp, or None while the clock isn't set."""
def last_time(alarm: dict[str, Any], now: int) -> int | None:
    """When *alarm* last came due at or before *now*, or None."""
def next_time(alarm: dict[str, Any], now: int) -> int | None:
    """When *alarm* next comes due after *now*."""
def listing() -> list[dict[str, Any]]:
    """Every alarm, earliest time of day first: copies, to read."""
def save_alarm(alarm: dict[str, Any]) -> dict[str, Any]:
    """Add *alarm*, or change the one with its ``id``; returns it as kept."""
def turn(alarm_id: int, on: bool) -> dict[str, Any]:
    """Turn the alarm *alarm_id* on or off."""
def remove(alarm_id: int) -> None:
    """Delete the alarm *alarm_id*; a snooze of it goes too."""
def next_alarm(now: int | None = None) -> tuple[int, dict[str, Any]] | None:
    """``(when, alarm)`` for the next alarm to ring, a snoozed one included, or None."""

class Alarms(Service):
    """The alarm clock service."""

    parts: Any
    chimes: Chimes
    out: Any
    card: Any
    def __init__(self, app: Any, settings: dict[str, Any], parts: Any = None) -> None: ...
    def ringing(self) -> dict[str, Any] | None:
        """The ringing alarm: ``{"id", "since", "label", "time"}``, or None."""
    def snoozed(self) -> dict[str, Any] | None:
        """The snoozed alarm: ``{"id", "until", "label", "time"}``, or None."""
    def armed(self) -> dict[str, Any] | None:
        """The next alarm set to ring, a snoozed one included, or None with none on."""
    def now(self) -> int | None:
        """The local time as a stamp, or None while it isn't known."""
    def snooze(self) -> None:
        """Stop the ringing, and ring again in `SNOOZE_S`."""
    def dismiss(self) -> None:
        """Stop: the ringing ends, and a snooze of it with it."""
    def forget(self, alarm_id: int) -> None:
        """The alarm *alarm_id* was deleted: its snooze goes."""
    def show_card(self) -> Any:
        """Show the ringing card over the running app."""
    def level(self, age: float) -> float:
        """The chime's level *age* seconds into ringing."""
