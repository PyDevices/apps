# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The board's name comes from ``boarddev.name()``: the board's settings move an older
``settings.json`` hostname into it once, and pass no name of their own."""

import contextlib
import importlib.util
import inspect
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import _bare

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))

# applibs.app.settings needs only applibs.app.data; the rest of applibs.app wants icons.
_spec = importlib.util.spec_from_file_location("applibs.app.data", os.path.join(ROOT, "lib", "applibs", "app", "data.py"))
data = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(data)


class _BoardDev:
    """``boarddev``'s name, with its rule that a name has no spaces."""

    def __init__(self, saved="omnipython-a1b2c3"):
        self.saved = saved
        self.set = []

    def name(self, new=0):
        if new == 0:
            return self.saved
        if " " in new:
            raise ValueError("a board name holds only letters, digits and hyphens")
        self.set.append(new)
        self.saved = new


class _Touchkit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        data.set_root(self.tmp.name)
        self.addCleanup(data.set_root, None)
        self.boarddev = _BoardDev()
        fakes = {
            "boarddev": self.boarddev,
            "boardssdp": mock.MagicMock(spec=["advertise"]),
            "lvgl": mock.MagicMock(),
            "applibs.app": _bare.package("applibs.app", data=data),
            "applibs.app.data": data,
        }
        patcher = mock.patch.dict(sys.modules, fakes)
        patcher.start()
        self.addCleanup(patcher.stop)
        for m in ("applibs.app.settings", "applibs.app.wifi"):
            sys.modules.pop(m, None)
        from applibs.app import wifi as net, settings

        self.net, self.settings = net, settings
        timers = mock.patch.object(net, "multimer")
        timers.start()
        self.addCleanup(timers.stop)

    def write(self, saved):
        with open(os.path.join(self.tmp.name, "settings.json"), "w") as f:
            json.dump(saved, f)

    def read(self):
        with open(os.path.join(self.tmp.name, "settings.json")) as f:
            return json.load(f)


class MoveHostnameTest(_Touchkit):
    def test_a_saved_hostname_becomes_the_board_name_once(self):
        self.write({"hostname": "kitchen", "webrepl": False})
        self.assertEqual(self.settings.move_hostname(), "kitchen")
        self.assertEqual(self.boarddev.set, ["kitchen"])
        self.assertEqual(self.read(), {"webrepl": False})
        self.assertFalse(self.settings.get("webrepl"))
        self.assertIsNone(self.settings.move_hostname())
        self.assertEqual(self.boarddev.set, ["kitchen"])

    def test_a_name_the_board_cannot_take_is_dropped_and_said(self):
        self.write({"hostname": "my panel"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(self.settings.move_hostname())
        self.assertIn("hostname isn't kept", out.getvalue())
        self.assertEqual(self.boarddev.set, [])
        self.assertEqual(self.read(), {})

    def test_no_settings_file_is_left_alone(self):
        self.assertIsNone(self.settings.move_hostname())
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "settings.json")))

    def test_hostname_is_no_longer_a_setting(self):
        self.assertNotIn("hostname", self.settings.DEFAULTS)


class NetTest(_Touchkit):
    def test_the_hostname_shown_is_the_board_name(self):
        self.boarddev.saved = "attic"
        self.assertEqual(self.net.hostname(), "attic")

    def test_boot_moves_the_hostname_then_joins_under_the_board_name(self):
        self.write({"hostname": "porch"})
        wm = types.SimpleNamespace(connect=mock.MagicMock(return_value="10.0.0.5"))
        with mock.patch.dict(sys.modules, {"wifi_manager": wm}), mock.patch.multiple(
            self.net, start_webrepl=mock.DEFAULT, keep_time=mock.DEFAULT, _needs_polling=lambda: False
        ):
            self.net.boot()
        wm.connect.assert_called_once_with(setup=False, deadline_s=self.net._BOOT_JOIN_S)
        self.assertEqual(self.boarddev.set, ["porch"])

    def test_boot_joins_with_an_older_wifi_manager_too(self):
        calls = []

        def connect(**kwargs):
            calls.append(kwargs)
            if "deadline_s" in kwargs:
                raise TypeError("unexpected keyword argument 'deadline_s'")
            return "10.0.0.5"

        wm = types.SimpleNamespace(connect=connect)
        with mock.patch.dict(sys.modules, {"wifi_manager": wm}), mock.patch.multiple(
            self.net, start_webrepl=mock.DEFAULT, keep_time=mock.DEFAULT, _needs_polling=lambda: False
        ) as patched:
            self.net.boot()
        self.assertEqual(calls[-1], {"setup": False})
        patched["start_webrepl"].assert_called_once_with()

    def test_setup_passes_no_name(self):
        wm = types.SimpleNamespace(run=mock.MagicMock(return_value=None))
        with mock.patch.dict(sys.modules, {"wifi_manager": wm}):
            self.net.setup_job()
        wm.run.assert_called_once_with()


class DeskClockTest(unittest.TestCase):
    def test_desk_clock_answers_to_the_board_name(self):
        import applibs.time.desk

        self.assertIsNone(inspect.signature(applibs.time.desk.run).parameters["hostname"].default)


if __name__ == "__main__":
    unittest.main()
