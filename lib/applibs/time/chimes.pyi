# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Two-note chimes for a ringing call, a new text and an alarm, over the music."""

from typing import Any

NOTES: dict[str, tuple[float, float]]
GAP_MS: int
LEVEL: float
DUCK: float
DUCK_MS: int
HOLD_MS: int
RISE_MS: int
ATTACK_S: float
FADE_S: float
WAVE_POINTS: int

class Chimes:
    """The chimes, and the mixer that carries them beside the music."""

    synth: Any
    mixer: Any
    played: list[str]
    def __init__(self) -> None: ...
    def mix(self, rate: int, music: Any = None, buffer_size: int | None = None) -> Any:
        """An audiosample for the speaker at *rate*: *music* with the chimes mixed in."""
    def play(self, kind: str, level: float = ...) -> bool:
        """Chime *kind*, "text", "call" or "alarm", each note peaking at *level*."""
    @property
    def sounding(self) -> bool:
        """True from a chime's start until the music is back up after it."""
    def close(self) -> None:
        """Let the mixer and its synthesizer go."""
