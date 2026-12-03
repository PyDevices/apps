# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the person's own folders on a computer, where the operating system keeps them."""

from typing import Callable

NAMES: tuple[str, ...]

def folder(
    name: str,
    platform: str | None = None,
    getenv: Callable[[str], str | None] | None = None,
    read_text: Callable[[str], str] | None = None,
) -> str:
    """Where the person's `name` folder (music, pictures, videos, documents) is,
    with `/` separators.

    Raises:
        ValueError: `name` isn't one of `NAMES`.
        OSError: Windows wouldn't say where the folder is, or there's no home folder.
    """
