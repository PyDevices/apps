# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""After the sink ends a session, the cast knocks again within a second.

A Wireless Display window that was minimized ends its session when it comes
back, and starts listening again a few seconds later. The cast tries again
every 0.3 s for 20 s after such a teardown, so the picture returns as soon as
the window is ready. After any other end it waits 3 s, as before.
"""
import types
import unittest
from unittest import mock

import _paths  # noqa: E402,F401  castdisplay and omnipython first on the path

from castdisplay import cast_display  # noqa: E402


def sleeps_before_each_session(script):
    """Run the cast's loop over scripted sessions.

    Each entry is the result a session returns, or an exception it raises.
    Returns how many 0.1 s sleeps the loop took before each session.
    """
    cd = object.__new__(cast_display.CastDisplay)
    cd.kind = "windows"
    cd.sink = "sink"
    cd.name = "board"
    cd.log = lambda *a: None
    cd.uibc = types.SimpleNamespace(released=False, on_release=None, feed=lambda *a: None)
    cd.cast = types.SimpleNamespace(close=lambda: None)
    cd.audio = None
    cd._buf = bytearray(16)
    cd._stop = False
    cd._idr_before = 0
    cd.sessions = 0
    cd._session = None
    cd._running = True
    sleeps = [0]
    waits = []
    steps = list(script)

    class FakeSession:
        def __init__(self, sink, name=None, log=None, on_input=None):
            self.idr_requests = 0

        def let_go_of_pointer(self):
            pass

        def run(self, make, seconds=0, idle_after_done=0, stop=None):
            waits.append(sleeps[0])
            sleeps[0] = 0
            step = steps.pop(0)
            if not steps:
                cd._stop = True
            if isinstance(step, Exception):
                raise step
            return step

    def sleep(seconds):
        sleeps[0] += 1

    with mock.patch.object(cast_display, "Session", FakeSession), mock.patch.object(cast_display.time, "sleep", sleep):
        cd._run()
    return waits


class ReconnectTest(unittest.TestCase):
    def test_a_teardown_is_followed_by_a_quick_retry(self):
        # 0.3 s after the teardown, and again after a failed
        # connect inside the 20 s that follow it
        waits = sleeps_before_each_session(["teardown", OSError("connect"), "timeout"])
        self.assertEqual(waits[1:], [3, 3])

    def test_any_other_end_waits_three_seconds(self):
        waits = sleeps_before_each_session(["finished", "timeout"])
        self.assertEqual(waits[1:], [30])

    def test_a_failure_with_no_teardown_before_it_waits_three_seconds(self):
        waits = sleeps_before_each_session([OSError("no route"), "timeout"])
        self.assertEqual(waits[1:], [30])


if __name__ == "__main__":
    unittest.main()
