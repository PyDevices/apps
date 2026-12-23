# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Improv turns Bluetooth LE on outside every timer callback.

On a board whose Bluetooth runs from MicroPython's scheduler (a Pico W),
``BLE().active(True)`` from inside a scheduled callback never returns, and
LVGL's timers are scheduled callbacks there. These fakes stand in for the
radio, bledev and applibs.app's loop, and note where the radio was turned on.
"""

import importlib
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))


class _Board:
    """The radio, the scheduler and applibs.app's loop, as Improv sees them."""

    def __init__(self, fail=None):
        self.in_callback = False
        self.active = False
        self.turned_on = []  # True for each start made inside a callback
        self.fail = fail
        self.turns = []
        self.serving = True

    def ensure_active(self):
        if self.active:
            return
        self.turned_on.append(self.in_callback)
        if self.fail is not None:
            raise OSError(self.fail)
        self.active = True

    def next_turn(self, fn, arg):
        if not self.serving:
            return False
        self.turns.append((fn, arg))
        return True

    def run_turns(self):
        while self.turns:
            fn, arg = self.turns.pop(0)
            fn(arg)


class _Radio:
    """``bluetooth.BLE()``: the one radio, on or off."""

    def __init__(self, board):
        self.board = board

    def active(self, on=None):
        if on is None:
            return self.board.active
        if on:
            self.board.ensure_active()
        return self.board.active


class _Server:
    def __init__(self, board, ble, on_join=None):
        self.board = board
        self.name = "Pico-Plus-2-W"

    async def serve(self):
        # bledev registers the GATT table first, which turns the radio on
        # through aioble when it's still off.
        self.board.ensure_active()
        while True:
            await _Pause()


class _Pause:
    def __await__(self):
        yield


class _Task:
    def __init__(self, coro):
        self.coro = coro
        self._done = False

    def step(self):
        try:
            self.coro.send(None)
        except StopIteration:
            self._done = True

    def done(self):
        return self._done

    def cancel(self):
        self.coro.close()
        self._done = True


class ImprovTest(unittest.TestCase):
    def setUp(self, fail=None):
        import applibs

        self.board = board = _Board(fail)
        self.tasks = []
        self.timers = []

        def step():
            for task in self.tasks:
                if not task.done():
                    task.step()
            return True

        def create_task(coro):
            task = _Task(coro)
            self.tasks.append(task)
            return task

        def every(period, fn, *, name):
            timer = mock.Mock()
            timer.fn = fn
            self.timers.append(timer)
            return timer

        bledev = types.ModuleType("bledev")
        bledev.step = step
        bledev.auto = types.SimpleNamespace(adapter=lambda: object())
        self.server = mock.Mock(side_effect=lambda ble, **options: _Server(board, ble, options.get("on_join")))
        bledev.improv = types.SimpleNamespace(Server=self.server)
        self.catalog = types.SimpleNamespace(names=[], is_script=lambda name: True)
        self.web = mock.Mock()
        setup = types.SimpleNamespace(web=self.web, discover=mock.Mock())
        fakes = {
            "bluetooth": types.SimpleNamespace(BLE=lambda: _Radio(board)),
            "bledev": bledev,
            "bledev.auto": bledev.auto,
            "bledev.improv": bledev.improv,
            "multimer": types.SimpleNamespace(every=every),
            "applibs.app": types.SimpleNamespace(foreground=types.SimpleNamespace(next_turn=board.next_turn)),
            "applibs.app.boardshell": types.SimpleNamespace(launcher=self.catalog),
            "applibs.setup": setup,
        }
        patcher = mock.patch.dict(sys.modules, fakes)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The from-import also sees a real Setup imported by an earlier test.
        setup_attr = mock.patch.object(applibs, "setup", setup, create=True)
        setup_attr.start()
        self.addCleanup(setup_attr.stop)
        # A fresh module each time: another test's import leaves the old one
        # on the applibs.bt package, where "from applibs.bt import improv" finds it.
        sys.modules.pop("applibs.bt.improv", None)
        improv = importlib.import_module("applibs.bt.improv")

        self.improv = improv
        self.addCleanup(improv.stop)
        possible = mock.patch.object(improv, "possible", return_value=True)
        possible.start()
        self.addCleanup(possible.stop)
        create = mock.patch.object(improv.asyncio, "create_task", create_task)
        create.start()
        self.addCleanup(create.stop)
        self.addCleanup(improv.stop)

    def tick(self):
        """Run the timers in a scheduled callback, as on the board."""
        self.board.in_callback = True
        try:
            for timer in list(self.timers):
                if not timer.deinit.called:
                    timer.fn(timer)
        finally:
            self.board.in_callback = False


class StartTest(ImprovTest):
    def test_the_radio_turns_on_as_it_starts_not_in_a_timer(self):
        self.assertTrue(self.improv.start())  # applibs.app.wifi.boot, on the main thread
        for _ in range(3):
            self.tick()
        self.assertEqual(self.board.turned_on, [False])
        self.assertTrue(self.improv.running())
        self.assertEqual(self.server.call_args.kwargs["redirect"], "http://{ip}/")

    def test_setup_is_the_redirect_when_installed(self):
        self.catalog.names.append("setup")
        self.assertTrue(self.improv.start())
        self.web.serve.assert_called_once_with()
        self.assertEqual(self.server.call_args.kwargs["redirect"], "http://{ip}/setup/")

    def test_a_start_from_a_timer_waits_for_the_loop(self):
        self.board.in_callback = True
        self.assertTrue(self.improv.start_soon())
        self.board.in_callback = False
        self.assertEqual(self.board.turned_on, [])
        self.assertFalse(self.improv.running())
        self.board.run_turns()
        self.assertEqual(self.board.turned_on, [False])
        self.assertTrue(self.improv.running())

    def test_a_start_from_a_timer_asks_once(self):
        self.assertTrue(self.improv.start_soon())
        self.assertTrue(self.improv.start_soon())
        self.assertEqual(len(self.board.turns), 1)

    def test_with_no_loop_a_start_from_a_timer_waits_for_the_next(self):
        self.board.serving = False
        self.assertFalse(self.improv.start_soon())
        self.assertEqual(self.board.turned_on, [])

    def test_a_stop_cancels_a_start_still_waiting(self):
        self.improv.start_soon()
        self.improv.stop()
        self.board.run_turns()
        self.assertEqual(self.board.turned_on, [])
        self.assertFalse(self.improv.running())


class RadioFailsTest(ImprovTest):
    def setUp(self):
        super().setUp(fail=110)  # ETIMEDOUT: the controller never answered

    def test_a_radio_that_wont_start_leaves_improv_off_for_good(self):
        with mock.patch("builtins.print") as said:
            self.assertFalse(self.improv.start())
        self.assertIn("Bluetooth didn't start", " ".join(str(a) for a in said.call_args.args))
        self.assertFalse(self.improv.running())
        self.assertEqual(self.timers, [])
        # applibs.app.wifi's timer asks again every few seconds: no more tries.
        self.assertFalse(self.improv.start_soon())
        self.assertFalse(self.improv.start())
        self.assertEqual(len(self.board.turned_on), 1)


class RadioBusyTest(ImprovTest):
    def setUp(self):
        super().setUp(fail=16)  # EBUSY: firmware refusing inside a callback

    def test_a_start_refused_in_a_callback_moves_to_the_loop(self):
        self.board.in_callback = True
        self.assertTrue(self.improv.start())
        self.board.in_callback = False
        self.assertFalse(self.improv.running())
        self.board.fail = None
        self.board.run_turns()
        self.assertTrue(self.improv.running())
        self.assertEqual(self.board.turned_on, [True, False])


if __name__ == "__main__":
    unittest.main()
