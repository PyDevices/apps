# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The other player for test_app's network test, in a process of its own.

It prints its UDP port, accepts the first invitation, answers White's first
move with e7e5, prints each message it hears and stops after a few seconds.
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from chess import net  # noqa: E402


class _Finder:
    def advertise(self, name, port):
        pass

    def find(self, name=None, timeout=2):
        return []

    def deinit(self):
        pass


match = net.Match("b", _Finder())
print("port", match.link.transport.port, flush=True)
end = time.monotonic() + float(sys.argv[1] if len(sys.argv) > 1 else 5)
while time.monotonic() < end:
    for kind, args in match.poll():
        print(kind, " ".join(args), flush=True)
        if kind == "invite":
            match.send("accept", "b")
        elif kind == "move" and args[0] == "0":
            match.send("move", 1, "e7e5")
    time.sleep(0.005)
match.close()
