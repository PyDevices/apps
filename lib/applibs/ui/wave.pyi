# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw a block of audio as a waveform: one line, a column per pixel."""

from typing import Any, Sequence

class Waveform:
    """A waveform of samples from -*full* to *full*."""

    w: int
    h: int
    full: int
    base: Any
    line: Any
    columns: list[tuple[int, int]] | None
    def __init__(self, parent: Any, w: int, h: int, color: Any = None, full: int = 32768) -> None: ...
    def set(self, samples: Sequence[float]) -> None:
        """Draw *samples*; an empty block draws silence."""
