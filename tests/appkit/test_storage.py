# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.storage: a board's flash, SD card and USB flash drive as endpointkit
``storage`` endpoints, mounted and unmounted through `applibs.app.places`.

    python -m unittest discover -s tests/appkit -p test_storage.py

It needs endpointkit from the omnipython checkout (``OMNIPYTHON_LIB``, or one
beside this repository), and skips without it. The filesystem is a stand-in
that remembers what is mounted where.
"""

import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

from _harness import OMNIPYTHON_LIB

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib")
_KIT = None if OMNIPYTHON_LIB is None else OMNIPYTHON_LIB.parent / "packages" / "endpointkit"


def _load(name, modules):
    spec = importlib.util.spec_from_file_location("applibs.app." + name, os.path.join(_LIB, "applibs", "app", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class _Disk:
    """``os`` as places and storage use it: mounts are remembered by path."""

    def __init__(self, refuse=False):
        self.mounted = {}
        self.calls = []
        self.refuse = refuse

    def stat(self, path):
        if path in self.mounted:
            return (0x4000,) + (0,) * 9
        raise OSError(2)

    def mount(self, dev, path, readonly=True):
        self.calls.append(("mount", path, readonly))
        if self.refuse:
            raise OSError(19)
        self.mounted[path] = dev

    def umount(self, path):
        self.calls.append(("umount", path))
        del self.mounted[path]


class _Card:
    def __init__(self):
        self.freed = 0

    def deinit(self):
        self.freed += 1


@unittest.skipIf(_KIT is None or not (_KIT / "endpointkit").is_dir(), "needs endpointkit from an omnipython checkout")
class StorageTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(_KIT))
        self.addCleanup(sys.path.remove, str(_KIT))
        import endpointkit

        self.ek = endpointkit
        data = types.SimpleNamespace(desktop=lambda: False)
        package = types.ModuleType("applibs.app")
        package.__path__ = [os.path.join(_LIB, "applibs", "app")]
        package.data = data
        userfolders = _load("userfolders", {})
        package.userfolders = userfolders
        mods = {"applibs.app": package, "applibs.app.data": data, "applibs.app.userfolders": userfolders}
        self.places = _load("places", mods)
        package.places = self.places
        mods["applibs.app.places"] = self.places
        self.storage = _load("storage", mods)
        self.disk = _Disk()
        self.card = _Card()
        self.plugged = [False]
        board = types.SimpleNamespace(sdcard=lambda: self.card)
        patches = [mock.patch.object(self.places, "os", self.disk), mock.patch.object(self.storage, "os", self.disk),
                   mock.patch.dict(sys.modules, {"board_peripherals": board})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.places.mount_drive = self._mount_drive
        self.reg = endpointkit.Registry()
        endpointkit.add_kind("storage", endpointkit.MANY, "Storage", "sd_card")
        self.provider = self.reg.register(self.storage.Places(drive=lambda: self.plugged[0], rescan_ms=0))

    def _mount_drive(self, write=False):
        if not self.plugged[0]:
            return False
        if "/usb" in self.disk.mounted:
            return True
        self.disk.mount("drive", "/usb", readonly=not write)
        return "drive"

    def ids(self):
        return [e.id for e in self.reg.endpoints("storage")]

    def test_flash_and_the_card_are_listed(self):
        self.assertEqual(self.ids(), ["place:flash", "place:card"])
        flash = self.reg.find("place:flash")
        self.assertEqual((flash.label, flash.state, flash.caps["path"]), ("Flash", self.ek.CONNECTED, "/"))
        card = self.reg.find("place:card")
        self.assertEqual((card.label, card.state, card.resources), ("SD card", self.ek.AVAILABLE, ("sd.0",)))

    def test_choosing_the_card_mounts_it_writable_and_letting_go_unmounts_it(self):
        self.reg.select("storage", "place:card")
        self.assertEqual(self.disk.calls, [("mount", "/sd", False)])
        self.reg.poll()
        self.assertEqual(self.reg.find("place:card").state, self.ek.CONNECTED)
        self.reg.select("storage", [])
        self.assertEqual(self.disk.calls[-1], ("umount", "/sd"))
        self.assertEqual(self.card.freed, 1)
        self.reg.poll()
        self.assertEqual(self.reg.find("place:card").state, self.ek.AVAILABLE)

    def test_a_card_that_wont_mount_says_so(self):
        self.disk.refuse = True
        self.reg.select("storage", "place:card")
        self.assertIn("No SD card answered", self.reg.find("place:card").error)

    def test_someone_elses_mount_is_left_alone(self):
        self.disk.mounted["/sd"] = "theirs"
        self.reg.poll()
        self.assertEqual(self.reg.find("place:card").state, self.ek.CONNECTED)
        self.reg.select("storage", "place:card")
        self.reg.select("storage", [])
        self.assertEqual(self.disk.calls, [])
        self.assertIn("/sd", self.disk.mounted)

    def test_a_drive_is_listed_while_plugged_in_and_mounts_when_chosen(self):
        self.assertNotIn("place:drive", self.ids())
        self.plugged[0] = True
        self.assertTrue(self.reg.poll())
        self.assertIn("place:drive", self.ids())
        self.reg.select("storage", "place:drive")
        self.assertEqual(self.disk.calls, [("mount", "/usb", False)])
        self.reg.poll()
        drive = self.reg.find("place:drive")
        self.assertEqual((drive.label, drive.state, drive.caps["path"]), ("USB flash drive", self.ek.CONNECTED, "/usb"))
        self.reg.select("storage", [])
        self.assertEqual(self.disk.calls[-1], ("umount", "/usb"))

    def test_a_poll_with_nothing_plugged_in_looks_at_the_card_only(self):
        # Where nothing is mounted, /usb is a lookup in flash that took
        # milliseconds at every rescan.
        looked = []
        stat = self.disk.stat

        def counted(path):
            looked.append(path)
            return stat(path)

        self.disk.stat = counted
        for _ in range(3):
            self.assertFalse(self.reg.poll())
        self.assertEqual(looked, ["/sd"] * 3)
        self.plugged[0] = True
        self.assertTrue(self.reg.poll())
        self.assertEqual(looked[-1], "/usb")

    def test_a_drive_mounted_before_the_first_look_is_followed_until_it_goes(self):
        self.disk.mounted["/usb"] = "theirs"
        reg = self.ek.Registry()
        reg.register(self.storage.Places(drive=lambda: False, rescan_ms=0))
        self.assertEqual(reg.find("place:drive").state, self.ek.CONNECTED)
        del self.disk.mounted["/usb"]
        self.assertTrue(reg.poll())
        self.assertIsNone(reg.find("place:drive"))

    def test_a_board_without_a_usb_host_looks_for_one_once(self):
        # A failed import isn't remembered on MicroPython, so looking again
        # at every rescan held the interpreter each time.
        tries = []
        real = __import__

        def no_host(name, *args, **kwargs):
            if name.startswith("usb"):
                tries.append(name)
                raise ImportError("no module named '_usbhost'")
            return real(name, *args, **kwargs)

        reg = self.ek.Registry()
        with mock.patch("builtins.__import__", no_host):
            reg.register(self.storage.Places(rescan_ms=0))
            reg.poll()
            reg.poll()
        self.assertEqual(tries, ["usb.core"])
        self.assertNotIn("place:drive", [e.id for e in reg.endpoints("storage")])

    def test_only_a_board_registers(self):
        self.storage._provider[:] = []
        with mock.patch.object(self.places, "host", lambda platform=None: "computer"):
            self.assertIsNone(self.storage.register(self.ek.Registry()))
        reg = self.ek.Registry()
        got = self.storage.register(reg)
        self.assertIs(reg.providers("storage")[0], got)
        self.storage._provider[:] = []


if __name__ == "__main__":
    unittest.main()
