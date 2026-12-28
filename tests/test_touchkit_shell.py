# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The board shell's Home button: the board's boot script only makes a TouchShell."""

import contextlib
import importlib
import io
import os
import runpy
import sys
import types
import unittest
from unittest import mock

import _bare

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))


_boardssdp = None


def setUpModule():
    # applibs.app.wifi lists the board in the Network folder once it's up. The
    # real boardssdp opens sockets and threads that outlive the tests.
    global _boardssdp
    _boardssdp = mock.patch.dict(sys.modules, {"boardssdp": mock.MagicMock(spec=["advertise"])})
    _boardssdp.start()


def tearDownModule():
    _boardssdp.stop()


class _Launcher:
    home = "home"
    current = "mediaplayer"

    def __init__(self):
        self.asked = []

    def request(self, name):
        self.asked.append(name)


class HomeButtonTest(unittest.TestCase):
    def test_the_button_goes_home_with_no_more_setup_than_making_the_shell(self):
        fakes = {
            "lvgl": mock.MagicMock(),
            "multimer": mock.MagicMock(),
            "applibs.ui.symbols": mock.MagicMock(),
            "applibs.ui.look": mock.MagicMock(),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules.pop("applibs.app.boardshell", None)
            shell = importlib.import_module("applibs.app.boardshell")  # not the package attribute an earlier import left

            shell.ui = fakes["applibs.ui.look"]
            shell.symbols = fakes["applibs.ui.symbols"]  # an earlier test may have left the real one on the package
            calls = []
            fakes["lvgl"].button.return_value.add_event_cb.side_effect = (
                lambda cb, *a: calls.append(cb)
            )
            launcher = _Launcher()
            with mock.patch.object(shell.TouchShell, "_boot_button"):
                shell.TouchShell(launcher, bar=False)
            self.assertEqual(len(calls), 1)
            calls[0](types.SimpleNamespace())
            self.assertEqual(launcher.asked, ["home"])
            sys.modules.pop("applibs.app.boardshell", None)


class BootButtonTest(unittest.TestCase):
    def boot_pin(self, board):
        fakes = {
            "lvgl": mock.MagicMock(),
            "multimer": mock.MagicMock(),
            "applibs.ui.symbols": mock.MagicMock(),
            "applibs.ui.look": mock.MagicMock(),
            "board_config": board,
            "machine": mock.MagicMock(),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules.pop("applibs.app.boardshell", None)
            shell = importlib.import_module("applibs.app.boardshell")  # not the package attribute an earlier import left

            s = types.SimpleNamespace(boot_pin="unset")
            with mock.patch("builtins.print") as printed:
                shell.TouchShell._boot_button(s)
            sys.modules.pop("applibs.app.boardshell", None)
        return s.boot_pin, printed.call_count

    def test_a_board_without_the_role_says_nothing(self):
        # The S3 Touch-LCD-7's GPIO0 is a line of its RGB panel, so it has no
        # boot_button role, and Home is the button on the screen.
        self.assertEqual(self.boot_pin(types.SimpleNamespace()), (None, 0))

    def test_a_role_that_fails_says_why(self):
        class Board:
            @property
            def boot_button(self):
                raise OSError("pin busy")

        self.assertEqual(self.boot_pin(Board()), (None, 1))

    def test_a_board_with_the_role_takes_its_presses(self):
        pin = mock.MagicMock()
        self.assertEqual(self.boot_pin(types.SimpleNamespace(boot_button=pin)), (pin, 0))
        pin.irq.assert_called_once()


class LendBootTest(unittest.TestCase):
    """An app that reads BOOT itself borrows it, and BOOT goes home again after."""

    def test_lent_boot_stops_going_home_until_given_back(self):
        fakes = {"lvgl": mock.MagicMock(), "multimer": mock.MagicMock(),
                 "applibs.ui.symbols": mock.MagicMock(),
                 "applibs.ui.look": mock.MagicMock(), "machine": mock.MagicMock()}
        with mock.patch.dict(sys.modules, fakes):
            sys.modules.pop("applibs.app.boardshell", None)
            shell = importlib.import_module("applibs.app.boardshell")  # not the package attribute an earlier import left

            pin = mock.MagicMock()
            s = types.SimpleNamespace(boot_pin=pin)
            give_back = shell.TouchShell.lend_boot(s)
            pin.irq.assert_called_once_with(handler=None)
            give_back()
            self.assertIs(pin.irq.call_args.kwargs["handler"], shell._boot_irq)
            none = types.SimpleNamespace(boot_pin=None)
            shell.TouchShell.lend_boot(none)()
            sys.modules.pop("applibs.app.boardshell", None)


class ClockOnJoinTest(unittest.TestCase):
    """The clock is set when the board joins a network, not when an app asks."""

    def _net(self, connected, due):
        radio = types.SimpleNamespace(connected=connected)
        worker = mock.MagicMock()
        worker.pending.return_value = False
        localtime = types.SimpleNamespace(due=lambda: due, resync_if_due=object())
        fakes = {
            "multimer": mock.MagicMock(),
            "wifi": types.SimpleNamespace(radio=radio),
            "wifi_manager": types.SimpleNamespace(connect=mock.MagicMock(return_value=None)),
            "webrepl": mock.MagicMock(),
            "applibs.app.worker": types.SimpleNamespace(shared=lambda: worker),
            "applibs.time": types.SimpleNamespace(localtime=localtime),
            "applibs.time.localtime": localtime,
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        return fakes, worker, localtime

    def _up(self, fakes):
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            result = net.up()
            timer = fakes["multimer"].every.call_args
            sys.modules.pop("applibs.app.wifi", None)
            return net, result, timer

    def test_joining_sets_the_clock_on_the_worker(self):
        fakes, worker, localtime = self._net(connected=True, due=True)
        net, result, timer = self._up(fakes)
        self.assertTrue(result)
        worker.submit.assert_called_once_with(localtime.resync_if_due, key="applibs.app.clock")
        self.assertEqual(timer.args[0], net._CLOCK_CHECK_MS)  # and checks again each minute

    def test_a_join_asks_once_and_leaves_retries_to_the_timer(self):
        fakes, worker, _ = self._net(connected=True, due=True)
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            for _ in range(5):  # an app polling up()
                net.up()
            self.assertEqual(worker.submit.call_count, 1)
            fakes["multimer"].every.call_args.args[1](None)  # a minute on, still unset
            self.assertEqual(worker.submit.call_count, 2)
            sys.modules.pop("applibs.app.wifi", None)

    def test_a_set_clock_is_left_alone_until_a_day_has_passed(self):
        fakes, worker, _ = self._net(connected=True, due=False)
        self._up(fakes)
        worker.submit.assert_not_called()

    def test_nothing_is_asked_before_the_board_has_joined(self):
        fakes, worker, _ = self._net(connected=False, due=True)
        _, result, _ = self._up(fakes)
        self.assertFalse(result)
        worker.submit.assert_not_called()

    def test_a_missing_clock_is_an_error_not_a_skip(self):
        fakes, worker, _ = self._net(connected=True, due=True)
        del fakes["applibs.time"], fakes["applibs.time.localtime"]
        fakes["applibs.time"] = None  # an import of None raises ImportError
        with self.assertRaises(ImportError):
            self._up(fakes)
        worker.submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class StartWebreplTest(unittest.TestCase):
    """WebREPL is started once, never over one that is listening, never on CircuitPython."""

    def _start(self, webrepl, implementation="micropython", configured=True):
        fakes = {
            "lvgl": mock.MagicMock(),
            "webrepl": webrepl,
            "webrepl_cfg": types.SimpleNamespace(PASS="secret") if configured else None,
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            out = io.StringIO()
            with mock.patch.object(net.sys, "implementation", types.SimpleNamespace(name=implementation)):
                with contextlib.redirect_stdout(out):
                    net.start_webrepl()
            sys.modules.pop("applibs.app.wifi", None)
        return out.getvalue()

    def test_it_starts_webrepl_when_nothing_has(self):
        web = types.SimpleNamespace(listen_s=None, start=mock.MagicMock())
        self._start(web)
        web.start.assert_called_once_with()

    def test_without_a_password_it_says_so_in_one_line_and_starts_nothing(self):
        web = types.SimpleNamespace(listen_s=None, start=mock.MagicMock())
        out = self._start(web, configured=False)
        web.start.assert_not_called()
        self.assertEqual(out.count("\n"), 1)
        self.assertIn("webrepl_setup", out)
        self.assertNotIn("NoneType", out)

    def test_a_real_failure_is_still_printed(self):
        web = types.SimpleNamespace(listen_s=None, start=mock.MagicMock(side_effect=OSError("port in use")))
        self.assertEqual(self._start(web), "applibs: webrepl: port in use\n")

    def test_it_leaves_a_listener_boot_py_started_alone(self):
        web = types.SimpleNamespace(listen_s=object(), start=mock.MagicMock())
        self._start(web)
        web.start.assert_not_called()

    def test_a_desktop_without_webrepl_is_quiet(self):
        with mock.patch.dict(sys.modules, {"webrepl": None}):
            self.assertEqual(self._start(None), "")

    def test_circuitpython_skips_it_without_a_word(self):
        web = mock.MagicMock()
        self.assertEqual(self._start(web, "circuitpython"), "")
        web.start.assert_not_called()


class OfflineJoinTest(unittest.TestCase):
    """An offline board joins through wifi_manager, which CircuitPython has too."""

    def _up(self, wifi, manager, cp=True):
        fakes = {
            "lvgl": mock.MagicMock(),
            "wifi": wifi,
            "wifi_manager": manager,
            "webrepl": mock.MagicMock(),
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = cp
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                results = [net.up() for _ in range(3)]
            sys.modules.pop("applibs.app.wifi", None)
        return results, out.getvalue()

    def test_circuitpython_joins_through_wifi_manager_without_printing_an_error(self):
        # CircuitPython's built-in wifi has a radio and nothing else.
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=False, ap_active=False))
        manager = types.SimpleNamespace(connect=mock.MagicMock(return_value=None))
        results, printed = self._up(wifi, manager)
        self.assertEqual(results, [False, False, False])
        self.assertEqual(printed, "")
        self.assertEqual(manager.connect.call_args.kwargs["setup"], False)

    def test_micropython_starts_one_join_in_the_background(self):
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=False, ap_active=False))
        manager = types.SimpleNamespace(connect=mock.MagicMock(return_value=None))
        results, printed = self._up(wifi, manager, cp=False)
        self.assertEqual(results, [False, False, False])
        self.assertEqual(printed, "")
        manager.connect.assert_called_once_with(setup=False, wait=False)

    def test_circuitpython_waits_longer_after_each_failed_join(self):
        # Its join blocks for seconds: an app polling every 500 ms mustn't
        # start one on every poll.
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=False, ap_active=False))
        manager = types.SimpleNamespace(connect=mock.MagicMock(return_value=None))
        now = [0]
        fakes = {
            "lvgl": mock.MagicMock(),
            "wifi": wifi,
            "wifi_manager": manager,
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = True  # this board runs CircuitPython
            with mock.patch.object(net, "_now_ms", lambda: now[0]):
                tries = []
                for step in range(0, 800_000, 500):  # a poll every 500 ms
                    now[0] = step
                    before = manager.connect.call_count
                    net.up()
                    if manager.connect.call_count > before:
                        tries.append(step)
                self.assertEqual(tries, [0, 30_000, 90_000, 210_000, 450_000, 750_000])
                # Joined, the wait starts over from 30 s.
                wifi.radio.connected = True
                with mock.patch.object(net, "keep_time"), mock.patch.object(net, "start_webrepl"):
                    self.assertTrue(net.up())
                wifi.radio.connected = False
                now[0] += 1
                net.up()
                self.assertEqual(net._retry_ms, net._CP_RETRY_MS)
            sys.modules.pop("applibs.app.wifi", None)

    def test_circuitpython_waits_for_the_hotspot_before_it_joins(self):
        # A join scans every channel and drags a running hotspot off its own,
        # so a phone can't finish joining it.
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=False, ap_active=True))
        manager = types.SimpleNamespace(connect=mock.MagicMock(return_value=None))
        fakes = {
            "lvgl": mock.MagicMock(),
            "wifi": wifi,
            "wifi_manager": manager,
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = True
            with mock.patch.object(net, "_now_ms", lambda: 0):
                self.assertFalse(net.up())
                manager.connect.assert_not_called()
                wifi.radio.ap_active = False
                net.up()
                manager.connect.assert_called_once()
            sys.modules.pop("applibs.app.wifi", None)


class DroppedNetworkTest(unittest.TestCase):
    """CircuitPython's radio stops retrying, so the board's poll never stops."""

    def _boot(self, wifi, joined, cp=True, no_clock=False):
        timers = mock.MagicMock()
        manager = types.SimpleNamespace(connect=mock.MagicMock(return_value="10.0.0.5" if joined else None))
        fakes = {
            "multimer": timers,
            "wifi": wifi,
            "wifi_manager": manager,
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = cp
            if no_clock:
                net._now_ms = mock.MagicMock(side_effect=AttributeError("monotonic"))
            with mock.patch.object(net, "keep_time"), mock.patch.object(net, "start_webrepl"):
                net.boot()
                polls = timers.every.call_args_list
                poll = polls[0].args[1] if polls else None
                timer = mock.MagicMock()
                if poll:
                    poll(timer)
            sys.modules.pop("applibs.app.wifi", None)
        return poll, timer

    def test_circuitpython_keeps_polling_after_joining_at_boot(self):
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=True))
        poll, timer = self._boot(wifi, joined=True)
        self.assertIsNotNone(poll)
        timer.deinit.assert_not_called()

    def test_circuitpython_keeps_polling_after_a_late_join(self):
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=True))
        poll, timer = self._boot(wifi, joined=False)
        self.assertIsNotNone(poll)
        timer.deinit.assert_not_called()

    def test_a_desktop_without_time_monotonic_boots_offline(self):
        # Windows MicroPython has no time.monotonic: only CircuitPython needs it.
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=False, ipv4_address=None))
        poll, _ = self._boot(wifi, joined=False, cp=False, no_clock=True)
        self.assertIsNotNone(poll)

    def test_micropython_stops_polling_once_joined(self):
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=True))
        poll, timer = self._boot(wifi, joined=False, cp=False)
        timer.deinit.assert_called_once()


class ScreenlessHomeTest(unittest.TestCase):
    def test_home_starts_after_an_offline_board_joins(self):
        timers = mock.MagicMock()
        shell = mock.MagicMock()
        shell.TouchLauncher.return_value.home = "home"
        shell.TouchLauncher.return_value.names = ("home",)
        appdev = mock.MagicMock()
        foreground = mock.MagicMock()
        portal = mock.MagicMock()
        improv = mock.MagicMock()
        address = None

        def serve():
            nonlocal address
            if address is not None:
                return
            shell.TouchLauncher.assert_not_called()
            improv.start.assert_called_once()
            address = "192.0.2.1"
            for call in timers.every.call_args_list:
                call.args[1](mock.MagicMock())

        fakes = {
            "applibs.app": _bare.package(
                "applibs.app", host=lambda: "board", run_pending_script=lambda: False,
                serve=serve, foreground=foreground, boardshell=shell,
            ),
            "applibs.app.shell": types.SimpleNamespace(fits_home=lambda: True),
            "applibs.app.settings": types.SimpleNamespace(move_hostname=lambda: None),
            "applibs.setup.web": types.SimpleNamespace(arm_open_window=lambda: None),
            "appdev": appdev,
            "board_config": types.SimpleNamespace(),
            "multimer": timers,
            "wifi_manager": types.SimpleNamespace(connect=lambda **kwargs: None),
        }
        fakes["applibs"] = _bare.package("applibs", app=fakes["applibs.app"])
        with mock.patch.dict(sys.modules, fakes):
            sys.modules.pop("applibs.app.wifi", None)
            net = importlib.import_module("applibs.app.wifi")
            with mock.patch.multiple(
                net, host=lambda: "board", _station_state=lambda: None, keep_time=lambda: None,
                ip=lambda: address, up=lambda: address is not None,
                _start_setup_portal=lambda: portal, improv=improv,
            ):
                runpy.run_path(os.path.join(ROOT, "apps", "home", "main.py"))

        portal.stop.assert_called_once()
        improv.stop.assert_called_once()
        shell.TouchLauncher.return_value.boot.assert_called_once_with("home")
        foreground.stop.assert_called_once()


class _FakeStation:
    """One ``network.WLAN(STA_IF)``: what it was told, and what it reports."""

    def __init__(self, active, connected, status):
        self._active = active
        self._connected = connected
        self._status = status
        self.told = []

    def active(self, flag=None):
        if flag is None:
            return self._active
        self.told.append(("active", flag))
        self._active = flag

    def isconnected(self):
        return self._connected

    def status(self, what=None):
        return self._status

    def connect(self, *args):
        self.told.append(("connect",) + args)

    def disconnect(self):
        self.told.append(("disconnect",))


class BootPyJoinedTest(unittest.TestCase):
    """A board whose boot.py joined Wi-Fi keeps that connection through Home's boot."""

    def _fakes(self, station, listening):
        network = types.SimpleNamespace(
            STA_IF=0,
            STAT_IDLE=1000,
            STAT_CONNECTING=1001,
            STAT_GOT_IP=1010,
            WLAN=lambda _interface: station,
        )
        self.manager = types.SimpleNamespace(connect=mock.MagicMock(return_value=None))
        self.webrepl = types.SimpleNamespace(
            listen_s=object() if listening else None, start=mock.MagicMock()
        )
        self.timers = mock.MagicMock()
        return {
            "network": network,
            "multimer": self.timers,
            "wifi": types.SimpleNamespace(radio=types.SimpleNamespace(connected=station._connected)),
            "wifi_manager": self.manager,
            "webrepl": self.webrepl,
            "webrepl_cfg": types.SimpleNamespace(PASS="secret"),
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }

    def _boot(self, station, listening=False):
        fakes = self._fakes(station, listening)
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = False
            with mock.patch.object(net, "keep_time") as keep_time:
                net.boot()
                self.keep_time = keep_time
                timers = self.timers.every.call_args_list
                self.poll = timers[0].args[1] if timers else None
                self.net = net
                if self.poll:
                    self.timer = mock.MagicMock()
                    self.poll(self.timer)
            sys.modules.pop("applibs.app.wifi", None)

    def test_a_connected_station_is_not_joined_again(self):
        station = _FakeStation(active=True, connected=True, status=1010)
        self._boot(station, listening=True)
        self.manager.connect.assert_not_called()
        self.assertEqual(station.told, [])

    def test_a_connected_station_keeps_the_webrepl_boot_py_started(self):
        station = _FakeStation(active=True, connected=True, status=1010)
        self._boot(station, listening=True)
        self.webrepl.start.assert_not_called()

    def test_a_connected_station_still_gets_the_clock_kept(self):
        station = _FakeStation(active=True, connected=True, status=1010)
        self._boot(station, listening=True)
        self.keep_time.assert_called()

    def test_a_connected_station_without_webrepl_gets_it(self):
        station = _FakeStation(active=True, connected=True, status=1010)
        self._boot(station, listening=False)
        self.webrepl.start.assert_called_once_with()
        self.manager.connect.assert_not_called()

    def test_an_active_idle_station_is_joined_as_before(self):
        station = _FakeStation(active=True, connected=False, status=1000)
        self._boot(station)
        self.assertEqual(
            self.manager.connect.call_args_list,
            [mock.call(setup=False, deadline_s=30), mock.call(setup=False, wait=False)],
        )

    def test_a_station_that_was_never_started_is_joined_as_before(self):
        station = _FakeStation(active=False, connected=False, status=1000)
        self._boot(station)
        self.assertEqual(
            self.manager.connect.call_args_list,
            [mock.call(setup=False, deadline_s=30), mock.call(setup=False, wait=False)],
        )

    def test_circuitpython_is_left_to_its_own_path(self):
        # No network module there: wifi_manager joins, or finds itself joined.
        station = _FakeStation(active=True, connected=True, status=1010)
        fakes = self._fakes(station, listening=False)
        fakes["network"] = None  # an import of None raises ImportError
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            net._CP = True
            self.assertIsNone(net._station_state())
            sys.modules.pop("applibs.app.wifi", None)


class SetupWifiStepTest(unittest.TestCase):
    def setUp(self):
        self.steps = importlib.import_module("applibs.setup.steps")
        self.enterContext(mock.patch.multiple(self.steps, _host=lambda: "board",
                                              _wifi=types.SimpleNamespace(join=mock.Mock())))
        firmware = types.SimpleNamespace(**{**vars(sys.implementation), "name": "micropython"})
        self.enterContext(mock.patch.object(sys, "implementation", firmware))

    def _board(self, *roles):
        return mock.patch.dict(sys.modules, {
            "network": types.SimpleNamespace(WLAN=mock.Mock()),
            "boarddev": types.SimpleNamespace(has_role=lambda name: name in roles),
        })

    def test_setup_offers_no_wifi_step_on_a_board_without_the_role(self):
        with self._board("ethernet"):
            self.assertFalse(self.steps._has_wifi())

    def test_setup_offers_the_wifi_step_on_a_board_with_the_role(self):
        with self._board("ethernet", "wlan"):
            self.assertTrue(self.steps._has_wifi())


class BoardRadioTest(unittest.TestCase):
    def setUp(self):
        self.wlan = mock.Mock(side_effect=RuntimeError("Wifi Unknown Error 0xffffffff"))
        self.ble = mock.Mock(side_effect=OSError(110))
        self.join = mock.Mock(return_value=None)
        self.wifinet = mock.Mock()
        self.eth_settings = {}
        self.env_get = mock.Mock(side_effect=self.eth_settings.get)
        self.lan = mock.Mock()
        self.lan.ifconfig.return_value = ("0.0.0.0",) * 4
        self.ethernet = mock.Mock(return_value=self.lan)
        fakes = {
            "applibs.app": _bare.package("applibs.app"),
            "applibs.app.settings": mock.Mock(),
            "applibs.setup.web": mock.Mock(),
            "network": types.SimpleNamespace(STA_IF=0, WLAN=self.wlan, LAN=lambda: self.lan),
            "bluetooth": types.SimpleNamespace(BLE=self.ble),
            "bledev": types.SimpleNamespace(),
            "bledev.auto": mock.Mock(),
            "bledev.improv": mock.Mock(),
            "boarddev": types.SimpleNamespace(name=lambda: "Ethernet board", env_get=self.env_get),
            "board_peripherals": types.SimpleNamespace(
                PERIPHERALS={"ethernet": object()}, ethernet=self.ethernet),
            "endpointkit.providers": types.SimpleNamespace(wifi=self.wifinet),
            "mdns": mock.Mock(),
            "wifi": None,
            "wifi_manager": types.SimpleNamespace(connect=self.join),
        }
        self.enterContext(mock.patch.dict(sys.modules, fakes))
        sys.modules.pop("applibs.bt.improv", None)
        sys.modules.pop("applibs.app.wifi", None)  # a fresh module cache per test
        self.improv = importlib.import_module("applibs.bt.improv")
        self.net = importlib.import_module("applibs.app.wifi")
        self.connections = importlib.import_module("applibs.app.connections")
        self.receivers = importlib.import_module("applibs.app.receivers")
        self.assertEqual(self.net.__file__, os.path.join(ROOT, "lib/applibs/app/wifi.py"))
        # Patch the firmware name after CPython has loaded the source modules.
        firmware = types.SimpleNamespace(**{**vars(sys.implementation), "name": "micropython"})
        self.enterContext(mock.patch.object(sys, "implementation", firmware))

    def _boot_board(self):
        with mock.patch.multiple(self.net, host=lambda: "board",
                                 start_webrepl=mock.Mock(), network_folder=mock.Mock()), \
                mock.patch.object(self.net.multimer, "every") as every:
            self.net.boot()
            return every

    def test_home_configures_static_ethernet_before_polling(self):
        self.eth_settings.update(OMNIPYTHON_ETH_IP="192.168.137.50",
                                 OMNIPYTHON_ETH_NETMASK="255.255.0.0",
                                 OMNIPYTHON_ETH_GATEWAY="192.168.137.1",
                                 OMNIPYTHON_ETH_DNS="192.168.137.53")

        def ifconfig(*args):
            if args:
                self.lan.ifconfig.return_value = args[0]
            return self.lan.ifconfig.return_value

        self.lan.ifconfig.side_effect = ifconfig
        every = self._boot_board()
        self.ethernet.assert_called_once_with()
        self.assertEqual(self.lan.method_calls, [
            mock.call.ifconfig(),
            mock.call.active(True),
            mock.call.ifconfig(("192.168.137.50", "255.255.0.0", "192.168.137.1", "192.168.137.53")),
            mock.call.ifconfig(),
        ])
        every.assert_not_called()

    def test_home_defaults_the_netmask_and_dns(self):
        self.eth_settings.update(OMNIPYTHON_ETH_IP="192.168.137.50",
                                 OMNIPYTHON_ETH_GATEWAY="192.168.137.1")
        self._boot_board()
        self.lan.ifconfig.assert_any_call(
            ("192.168.137.50", "255.255.255.0", "192.168.137.1", "192.168.137.1"))

    def test_home_uses_dhcp_without_a_static_ip(self):
        for ip in (None, "", "dhcp"):
            with self.subTest(ip=ip):
                self.eth_settings.clear()
                if ip is not None:
                    self.eth_settings["OMNIPYTHON_ETH_IP"] = ip
                self.lan.reset_mock()
                self._boot_board().assert_called_once()
                self.lan.active.assert_called_once_with(True)
                self.assertTrue(all(call == mock.call() for call in self.lan.ifconfig.call_args_list))

    def test_home_logs_the_invalid_static_key_and_keeps_dhcp(self):
        for key, value in (("IP", "192.168.137.999"), ("NETMASK", "255.0.255.0"),
                           ("GATEWAY", ""), ("GATEWAY", "bad"), ("DNS", "1.1.1")):
            with self.subTest(key=key, value=value):
                self.eth_settings.clear()
                self.eth_settings.update(OMNIPYTHON_ETH_IP="192.168.137.50",
                                         OMNIPYTHON_ETH_GATEWAY="192.168.137.1")
                self.eth_settings["OMNIPYTHON_ETH_" + key] = value
                self.lan.reset_mock()
                with mock.patch("builtins.print") as log:
                    self._boot_board().assert_called_once()
                log.assert_called_once()
                self.assertIn("OMNIPYTHON_ETH_" + key, str(log.call_args))
                self.lan.active.assert_called_once_with(True)
                self.assertTrue(all(call == mock.call() for call in self.lan.ifconfig.call_args_list))

    def test_home_restarts_dhcp_if_the_driver_rejects_the_static_tuple(self):
        self.eth_settings.update(OMNIPYTHON_ETH_IP="192.168.137.50",
                                 OMNIPYTHON_ETH_GATEWAY="192.168.137.1")

        def ifconfig(config=None):
            if isinstance(config, tuple):
                raise OSError("driver refused address")
            return self.lan.ifconfig.return_value

        self.lan.ifconfig.side_effect = ifconfig
        with mock.patch("builtins.print") as log:
            self._boot_board().assert_called_once()
        log.assert_called_once()
        self.lan.ifconfig.assert_any_call("dhcp")

    def test_home_keeps_running_if_ethernet_cannot_start(self):
        self.lan.active.side_effect = OSError("PHY unavailable")
        with mock.patch("builtins.print") as log:
            self._boot_board().assert_called_once()
        log.assert_called_once()
        self.env_get.assert_not_called()

    def test_home_preserves_an_ethernet_address_already_set_at_boot(self):
        self.lan.ifconfig.return_value = ("192.168.137.50",) * 4
        self.eth_settings.update(OMNIPYTHON_ETH_IP="192.168.137.51",
                                 OMNIPYTHON_ETH_GATEWAY="192.168.137.1")
        self._boot_board().assert_not_called()
        self.ethernet.assert_not_called()
        self.env_get.assert_not_called()
        self.lan.active.assert_not_called()
        self.assertTrue(all(call == mock.call() for call in self.lan.ifconfig.call_args_list))

    def test_home_does_not_start_ethernet_on_a_wifi_board(self):
        sys.modules["board_peripherals"].PERIPHERALS["wlan"] = object()
        # A failed station constructor still reaches wired address polling.
        self._boot_board().assert_called_once()
        self.ethernet.assert_not_called()
        self.env_get.assert_not_called()

    def test_home_skips_wifi_on_a_board_with_only_ethernet(self):
        self.assertNotIn("wifinet", self.connections.start(object()))
        with mock.patch.multiple(self.net, host=lambda: "desktop", keep_time=mock.Mock(),
                                 _host_ip=lambda: "192.0.2.8"):
            self.net.boot()
            self.assertEqual(self.net.ip(), "192.0.2.8")
            self.assertIsNone(self.net.rssi())
        self.wifinet.register.assert_not_called()
        self.wlan.assert_not_called()
        self.join.assert_not_called()
        self.ethernet.assert_not_called()

    def test_board_reads_its_ethernet_address_from_network_lan(self):
        lan = mock.Mock()
        lan.ifconfig.return_value = ("192.168.137.50", "255.255.255.0", "192.168.137.1", "1.1.1.1")
        sys.modules["network"].LAN = lambda: lan
        host_ip = mock.Mock(side_effect=NotImplementedError("no getsockname"))
        webrepl = mock.Mock()
        with mock.patch.multiple(self.net, host=lambda: "desktop", _host_ip=host_ip,
                                 start_webrepl=webrepl, network_folder=mock.Mock()):
            self.net.boot()
        with mock.patch.multiple(self.net, host=lambda: "board", _host_ip=host_ip):
            self.assertEqual(self.net.ip(), "192.168.137.50")
            lan.ifconfig.return_value = ("0.0.0.0",) * 4
            self.assertIsNone(self.net.ip())  # a board doesn't fall back to the route
        webrepl.assert_called_once_with()
        host_ip.assert_not_called()
        self.wlan.assert_not_called()

    def test_webrepl_waits_for_an_ethernet_address_that_comes_after_boot(self):
        address = [None]
        every = mock.Mock()
        webrepl = mock.Mock()
        with mock.patch.multiple(self.net, host=lambda: "desktop", _host_ip=mock.Mock(),
                                 start_webrepl=webrepl, network_folder=mock.Mock()), \
                mock.patch.object(self.net, "_wired_ip", lambda: address[0]), \
                mock.patch.object(self.net.multimer, "every", every):
            self.net.boot()
            webrepl.assert_not_called()
            poll = every.call_args[0][1]
            timer = mock.Mock()
            poll(timer)
            webrepl.assert_not_called()
            address[0] = "192.168.137.50"
            poll(timer)
        webrepl.assert_called_once_with()
        timer.deinit.assert_called_once_with()

    def test_a_wired_board_is_up_through_its_ethernet_address(self):
        lan = mock.Mock()
        lan.ifconfig.return_value = ("192.168.137.50",) * 4
        sys.modules["network"].LAN = mock.Mock(return_value=lan)
        no_getsockname = mock.Mock(side_effect=NotImplementedError)
        with mock.patch.multiple(self.net, host=lambda: "board", _host_ip=no_getsockname):
            self.assertTrue(self.net.up())
            lan.ifconfig.return_value = ("0.0.0.0",) * 4
            self.assertFalse(self.net.up())
        no_getsockname.assert_not_called()
        self.wlan.assert_not_called()

    def test_a_board_without_ethernet_starts_no_address_poll(self):
        sys.modules["board_peripherals"].PERIPHERALS = {"i2c": object()}
        self._boot_board().assert_not_called()
        self.ethernet.assert_not_called()
        self.env_get.assert_not_called()

    def test_improv_skips_ble_when_the_board_has_no_radio(self):
        with mock.patch("builtins.print"):
            self.assertFalse(self.improv.start())
        self.ble.assert_not_called()

    def test_wlan_constructor_failure_is_not_retried_during_home_boot(self):
        sys.modules["board_peripherals"] = None  # a board without a role list
        with mock.patch.multiple(self.net, host=lambda: "desktop", keep_time=mock.Mock(),
                                 _host_ip=lambda: None, improv=mock.Mock()):
            self.net.boot()
            self.assertIsNone(self.net.ip())
        self.wlan.assert_called_once_with(0)
        self.join.assert_not_called()

    def test_startup_receiver_browse_skips_the_missing_station(self):
        self.assertEqual(self.receivers.announced(), [])
        self.wlan.assert_not_called()


class WebreplOnTest(unittest.TestCase):
    def _on(self, listen_s):
        fakes = {
            "lvgl": mock.MagicMock(),
            "webrepl": types.SimpleNamespace(listen_s=listen_s, start=mock.MagicMock()),
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            result = net.webrepl_on()
            sys.modules.pop("applibs.app.wifi", None)
        return result

    def test_a_listener_boot_py_opened_counts(self):
        self.assertTrue(self._on(object()))

    def test_no_listener_does_not(self):
        self.assertFalse(self._on(None))


class OptionalModulesTest(unittest.TestCase):
    """Apps poll `up`, `ip` and `rssi`: where wifi or network is missing, it is
    looked for once, since a failed import searches the filesystem again."""

    def test_wifi_boot_reports_a_broken_setup_web_import(self):
        real = __import__

        def broken(name, *args, **kwargs):
            if name == "applibs.setup.web":
                raise ImportError("cannot import name 'hold' from 'multimer'", name="multimer")
            return real(name, *args, **kwargs)

        with mock.patch.dict(sys.modules, {
            "applibs.app": _bare.package("applibs.app"),
            "applibs.app.settings": types.SimpleNamespace(move_hostname=lambda: None),
        }):
            sys.modules.pop("applibs.app.wifi", None)
            net = importlib.import_module("applibs.app.wifi")
            with mock.patch.multiple(
                net, host=lambda: "board", _station_state=lambda: "connected",
                start_webrepl=lambda: None, network_folder=lambda: None, keep_time=lambda: None,
            ), mock.patch("builtins.__import__", broken):
                with self.assertRaisesRegex(ImportError, "cannot import name 'hold'"):
                    net.boot()

    def test_a_missing_module_is_looked_for_once(self):
        fakes = {
            "lvgl": mock.MagicMock(),
            "applibs.app.settings": types.SimpleNamespace(
                get=lambda key, default=None: default, move_hostname=lambda: None
            ),
        }
        tries = []
        real = __import__

        def missing(name, *args, **kwargs):
            if name in ("wifi", "network"):
                tries.append(name)
                raise ImportError(f"no module named {name!r}")
            return real(name, *args, **kwargs)

        with mock.patch.dict(sys.modules, fakes):
            sys.modules["applibs.app"] = _bare.package("applibs.app")
            sys.modules.pop("applibs.app.wifi", None)
            from applibs.app import wifi as net

            with mock.patch.object(net, "_host_ip", lambda: None), mock.patch("builtins.__import__", missing):
                for _ in range(2):
                    self.assertFalse(net.up())
                    self.assertIsNone(net.ip())
                    self.assertIsNone(net.rssi())
            sys.modules.pop("applibs.app.wifi", None)
        self.assertEqual(sorted(tries), ["network", "wifi"])
