# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A sample app that never fits: its start runs out of memory every time."""


def main(scope):
    raise MemoryError("memory allocation failed, allocating 262144 bytes")
