# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Backline's MIDI pedal and Stompbox's footswitch read the links chosen for
MIDI in in Connections, open no Bluetooth or USB-device link of their own, and
leave the board's shared port with the USB host using it.

    python -m unittest tests.test_pedal_midi_links
"""

import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, *path):
    # The module on its own: the app's package needs LVGL.
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


midipedal = _load("backline_midipedal", "programs", "backline", "midipedal.py")
footswitch = _load("stompbox_footswitch", "apps", "stompbox", "footswitch.py")


class Links:
    """Stand-ins for endpointkit, midiports and applibs.app.connections, made with `chosen` links."""

    def __init__(self, chosen, ours, busy=False):
        provider = object()
        self.merged = types.SimpleNamespace(provider=provider, closed=False)
        self.merged.close = lambda: setattr(self.merged, "closed", True)
        kit = types.ModuleType("endpointkit")
        kit.selected = lambda kind: [types.SimpleNamespace(provider=provider, label=c) for c in chosen]
        endpoints = types.ModuleType("midiports.endpoints")
        endpoints.register = lambda registry=None: None
        endpoints.merged_in = lambda: self.merged
        self.made = []
        ble = types.ModuleType("midiports.ble")
        ble.ports = lambda name: self.made.append(name) or (object(), object())
        usb_device = types.ModuleType("midiports.usb_device")
        usb_device.ports = lambda: self.made.append("usb_device") or (object(), object())
        self.host = []
        usb_host = types.ModuleType("midiports.usb_host")
        self.host_in, self.host_out = object(), object()
        usb_host.all_ports = lambda: self.host.append("all_ports") or (self.host_in, self.host_out)
        ports = types.ModuleType("midiports")
        ports.__path__ = []
        ports.endpoints, ports.ble, ports.usb_device, ports.usb_host = endpoints, ble, usb_device, usb_host
        connections = types.ModuleType("applibs.app.connections")
        connections.usb_host_ours = lambda: ours
        connections.start_usb_host = lambda: not busy
        connections.usb_host_status = lambda: "A USB host is using this port." if busy else ""
        appmod = types.ModuleType("applibs.app")
        appmod.__path__ = []
        appmod.connections = connections
        self.modules = {"endpointkit": kit, "midiports": ports, "midiports.endpoints": endpoints,
                        "midiports.ble": ble, "midiports.usb_device": usb_device,
                        "midiports.usb_host": usb_host, "applibs.app": appmod, "applibs.app.connections": connections}

    def __enter__(self):
        patcher = mock.patch.dict(sys.modules, self.modules)
        patcher.start()
        self.patcher = patcher
        return self

    def __exit__(self, *exc):
        self.patcher.stop()


class BacklinePedal(unittest.TestCase):
    def test_with_no_spec_it_reads_the_links_chosen(self):
        with Links(["Paired device over Bluetooth"], True) as links:
            self.assertIs(midipedal.open_input(spec=None, prefs={}), links.merged)

    def test_with_nothing_chosen_there_is_no_input(self):
        with Links([], True) as links:
            self.assertIsNone(midipedal.open_input(prefs={}))
            self.assertTrue(links.merged.closed)

    def test_no_bluetooth_or_usb_device_of_its_own(self):
        with Links(["x"], True) as links:
            for spec in ("ble:Backline", "ble", "usb_device"):
                with self.assertRaises(ValueError):
                    midipedal.open_input(spec=spec)
            self.assertEqual(links.made, [])

    def test_a_busy_usb_port_reports_the_refusal(self):
        with Links([], True, busy=True) as links:
            with self.assertRaisesRegex(OSError, "USB host is using this port"):
                midipedal.open_input(spec="usb_host")
            self.assertEqual(links.host, [])

    def test_the_usb_host_waits_for_the_port_to_be_the_apps(self):
        with Links([], False) as links:
            with self.assertRaises(OSError):
                midipedal.open_input(spec="usb_host")
            self.assertEqual(links.host, [])
        with Links([], True) as links:
            midipedal.open_input(spec="usb_host")
            self.assertEqual(links.host, ["all_ports"])


class StompboxSwitches(unittest.TestCase):
    def test_the_links_chosen_are_read(self):
        with Links(["MIDI socket"], True) as links:
            ports, names = footswitch.open_input()
            self.assertEqual((ports, names), ([links.merged], "MIDI socket"))

    def test_no_bluetooth_of_its_own(self):
        with Links([], True) as links:
            with self.assertRaises(ValueError):
                footswitch.open_input("ble:Stompbox")
            self.assertEqual(links.made, [])

    def test_a_busy_usb_port_reports_the_refusal(self):
        with Links([], True, busy=True) as links:
            with self.assertRaisesRegex(OSError, "USB host is using this port"):
                footswitch.open_input("usb_host")
            self.assertEqual(links.host, [])

    def test_the_usb_host_waits_for_the_port_to_be_the_apps(self):
        with Links([], False) as links:
            with self.assertRaises(OSError):
                footswitch.open_input("usb_host")
            with mock.patch.object(footswitch.sys, "platform", "esp32"):
                self.assertEqual(footswitch.open_input(), ([], ""))
            self.assertEqual(links.host, [])
        with Links([], True) as links:
            ports, names = footswitch.open_input("usb_host")
            self.assertEqual((ports, names, links.host), ([links.host_in], "USB MIDI", ["all_ports"]))

    def test_usb_footswitch_polling_skips_the_output(self):
        with Links([], True) as links, mock.patch.object(footswitch.sys, "platform", "esp32"):
            self.assertEqual(footswitch.open_input(), ([links.host_in], "USB MIDI"))


if __name__ == "__main__":
    unittest.main()
