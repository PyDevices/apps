# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A game over Bluetooth LE, with bledev's pretend radio standing in for a
board (the host) and a browser page (the guest)."""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from chess import ble, net  # noqa: E402


def _skip_or_fail(why):
    if os.environ.get("CHESS_REQUIRE"):
        raise AssertionError(why)
    raise unittest.SkipTest(why)


def _wait(side, want, seconds=5):
    heard = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        heard += side.poll()
        if any(kind == want for kind, _ in heard):
            return heard
        time.sleep(0.01)
    raise AssertionError("no %r; heard %r" % (want, heard))


class BluetoothGame(unittest.TestCase):
    def setUp(self):
        try:
            from bledev.fake import Air, FakeBLE
        except ImportError:
            _skip_or_fail("no bledev here")
        self.runner = ble._Thread()
        air = Air()
        # The adapters belong to the runner's loop, as on Windows.
        board = self.runner.start(_make(FakeBLE, air, True)).result(2)
        page = self.runner.start(_make(FakeBLE, air, False)).result(2)
        self.host = ble.Host("a-board-with-a-long-name", ble=board, runner=self.runner)
        self.guest = ble.Guest("a-page-with-a-long-name", ble=page, runner=self.runner)
        self.addCleanup(self._end)

    def _end(self):
        for side in (self.host, self.guest):
            side._closed = True
            if side._task is not None:
                side._task.cancel()
        time.sleep(0.1)
        self.runner.stop()

    def test_the_page_asks_and_they_play(self):
        host, guest = self.host, self.guest
        # The names make each line longer than one 20-byte piece.
        guest.pick()
        self.assertIn(("invite", ["a-page-with-a-long-name"]), _wait(host, "invite"))
        self.assertTrue(host.alive and guest.alive)
        host.send("accept", "a-board-with-a-long-name")
        self.assertIn(("accept", ["a-board-with-a-long-name"]), _wait(guest, "accept"))
        guest.send("move", 0, "e2e4")
        guest.send("move", 2, "g1f3")
        heard = _wait(host, "move")
        heard += [] if len(heard) > 1 else _wait(host, "move")
        self.assertEqual([m for m in heard if m[0] == "move"], [("move", ["0", "e2e4"]), ("move", ["2", "g1f3"])])
        host.send("move", 1, "e7e5")
        self.assertIn(("move", ["1", "e7e5"]), _wait(guest, "move"))

    def test_leaving_hangs_up_after_the_bye(self):
        host, guest = self.host, self.guest
        guest.pick()
        _wait(host, "invite")
        guest.send("bye")
        guest.forget_peer()
        self.assertIn(("bye", []), _wait(host, "bye"))
        end = time.monotonic() + 3
        while (guest.alive or host.alive) and time.monotonic() < end:
            time.sleep(0.01)
        self.assertFalse(guest.alive or host.alive)
        # The host serves the next page.
        guest.pick()
        _wait(host, "invite")

    def test_a_dropped_link_reads_as_leaving(self):
        host, guest = self.host, self.guest
        guest.pick()
        _wait(host, "invite")
        # The board goes out of range, say.
        self.runner.start(host.connection.disconnect()).result(2)
        self.assertIn(("bye", []), _wait(guest, "bye"))
        self.assertIn(("bye", []), _wait(host, "bye"))


async def _make(cls, air, peripheral):
    return cls(air=air, peripheral=peripheral)


class _Side:
    find = None

    def __init__(self, alive=True):
        self.inbox = []
        self.sent = []
        self.alive = alive
        self.waiting = 0
        self.forgot = False

    def poll(self):
        got, self.inbox = self.inbox, []
        return got

    def send(self, kind, *args):
        self.sent.append((kind, args))

    def forget_peer(self):
        self.forgot = True

    def close(self):
        pass


class MatchesTests(unittest.TestCase):
    def test_the_game_is_with_the_one_that_spoke(self):
        lan, bt = _Side(), _Side()
        both = net.Matches("me", [lan, bt])
        bt.inbox = [("invite", ["page"])]
        self.assertEqual(both.poll(), [("invite", ["page"])])
        both.send("accept", "me")
        self.assertEqual(bt.sent, [("accept", ("me",))])
        # Someone on the network asks meanwhile: not heard in this game.
        lan.inbox = [("invite", ["pc"])]
        self.assertEqual(both.poll(), [])
        both.forget_peer()
        self.assertTrue(bt.forgot)
        lan.inbox = [("invite", ["pc"])]
        self.assertEqual(both.poll(), [("invite", ["pc"])])
        self.assertIs(both.current, lan)


if __name__ == "__main__":
    unittest.main()
