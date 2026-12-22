# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the Wi-Fi, board name and assistant steps from their existing stores."""

from . import Step as _Step

def wifi() -> _Step: ...
def name() -> _Step: ...
def assistant() -> _Step: ...
