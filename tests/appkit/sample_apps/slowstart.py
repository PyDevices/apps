# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app that takes a while to start, as a big one does: timers come due
while its module imports and while its main() builds."""

import multimer

from . import _common
from . import shared

# A check arms a timer here, and the wait delivers what comes due, as a
# host that delivers between bytecodes does in the middle of a long import.
if shared.at_import is not None:
    shared.at_import()
multimer.sleep_ms(20)

state = {}


def main(scope):
    shared.started_open = not scope.closed
    multimer.sleep_ms(20)
    _common.build(scope, state, 3)
    shared.last_started = "slowstart"
