# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.places: where each kind of file lives on a board, a computer and in a
browser, and mounting and unmounting the SD card and a USB flash drive.

    python -m unittest discover -s tests/appkit -p test_places.py

The cards are stand-ins with the methods the real ones have: ``machine.SDCard``
on an ESP32 and a USB drive have ``deinit``; micropython-lib's SPI
``sdcard.SDCard`` has only the block device calls.
"""

import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib")


def _load(name, modules):
    spec = importlib.util.spec_from_file_location("applibs.app." + name, os.path.join(_LIB, "applibs", "app", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


def _places(data=None):
    # By its file: the applibs.app package brings LVGL and icons, which this needs neither of.
    data = data or types.SimpleNamespace(desktop=lambda: False)
    package = types.ModuleType("applibs.app")
    package.__path__ = [os.path.join(_LIB, "applibs", "app")]
    package.data = data
    userfolders = _load("userfolders", {})
    package.userfolders = userfolders
    return _load("places", {"applibs.app": package, "applibs.app.data": data, "applibs.app.userfolders": userfolders})


def _data(desktop, root):
    real = _load("data", {})
    real.set_root(root)
    return types.SimpleNamespace(desktop=lambda: desktop, root=real.root, join=real.join, makedirs=real.makedirs)


class _SpiCard:
    """micropython-lib's sdcard.SDCard: a block device and nothing to free."""

    def readblocks(self, n, buf):
        pass

    def writeblocks(self, n, buf):
        pass

    def ioctl(self, op, arg):
        return 0


class _HostCard(_SpiCard):
    """machine.SDCard on an ESP32: deinit frees the SD host."""

    def __init__(self):
        self.freed = 0

    def deinit(self):
        self.freed += 1


class _Scope:
    def __init__(self):
        self.closers = []

    def on_close(self, fn):
        self.closers.append(fn)

    def close(self):
        for fn in self.closers:
            fn()


class CardTest(unittest.TestCase):
    def _hold(self, card, mount_fails=False):
        places = _places()
        board = types.SimpleNamespace(sdcard=lambda: card)
        calls = []

        def mount(dev, path, readonly=True):
            calls.append(("mount", path))
            if mount_fails:
                raise OSError(19)

        os_ = types.SimpleNamespace(stat=mock.Mock(side_effect=OSError(2)), mount=mount,
                                    umount=lambda path: calls.append(("umount", path)))
        scope = _Scope()
        with mock.patch.dict(sys.modules, {"board_peripherals": board}), mock.patch.object(places, "os", os_):
            held = places.hold_card(scope)
            scope.close()
        return held, calls

    def test_an_spi_card_unmounts_when_the_app_closes(self):
        card = _SpiCard()
        held, calls = self._hold(card)
        self.assertIs(held, card)
        self.assertEqual(calls, [("mount", "/sd"), ("umount", "/sd")])

    def test_a_machine_sdcard_is_freed_when_the_app_closes(self):
        card = _HostCard()
        held, calls = self._hold(card)
        self.assertIs(held, card)
        self.assertEqual(calls, [("mount", "/sd"), ("umount", "/sd")])
        self.assertEqual(card.freed, 1)

    def test_a_card_that_wont_mount_is_freed_and_reads_as_none(self):
        card = _HostCard()
        held, calls = self._hold(card, mount_fails=True)
        self.assertIs(held, False)
        self.assertEqual(calls, [("mount", "/sd")])
        self.assertEqual(card.freed, 1)


class SharedAsDriveTest(unittest.TestCase):
    """While the card is out over USB as a drive, the board stays off it."""

    def _kit(self, mode, local_id="0", resources=("sd.0",)):
        provider = types.SimpleNamespace(mode=mode)
        ep = types.SimpleNamespace(provider=provider, local_id=local_id, resources=resources)
        return types.SimpleNamespace(kinds=lambda: ["storage", "storage.out"],
                                     selected=lambda kind: [ep] if kind == "storage.out" else [])

    def _mount(self, kit):
        places = _places()
        made = []
        board = types.SimpleNamespace(sdcard=lambda: made.append("card") or _SpiCard())
        os_ = types.SimpleNamespace(stat=mock.Mock(side_effect=OSError(2)),
                                    mount=lambda dev, path, readonly=True: made.append("mount"))
        modules = {"board_peripherals": board, "endpointkit": kit}
        with mock.patch.dict(sys.modules, modules), mock.patch.object(places, "os", os_):
            got = places.mount_card(write=True)
        return got, made

    def test_a_card_shared_as_a_drive_isnt_touched(self):
        got, made = self._mount(self._kit(mode="0"))
        self.assertIs(got, False)
        self.assertEqual(made, [])

    def test_a_drive_chosen_but_refused_leaves_the_card_to_the_board(self):
        got, made = self._mount(self._kit(mode=None))
        self.assertIsNot(got, False)
        self.assertEqual(made, ["card", "mount"])

    def test_sharing_files_leaves_the_card_to_the_board(self):
        got, made = self._mount(self._kit(mode="files", local_id="files", resources=()))
        self.assertEqual(made, ["card", "mount"])

    def test_no_usb_roles_leaves_the_card_to_the_board(self):
        kit = types.SimpleNamespace(kinds=lambda: ["storage"], selected=lambda kind: 1 / 0)
        got, made = self._mount(kit)
        self.assertEqual(made, ["card", "mount"])


class SharedHoldTest(unittest.TestCase):
    """A service and an app hold the card at once: the last to let go unmounts it."""

    def setUp(self):
        self.places = _places()
        self.cards = [_SpiCard()]
        self.calls = []

        def sdcard():
            if not self.cards:
                raise OSError(19)
            return self.cards[0]

        def mount(dev, path, readonly=True):
            self.calls.append(("mount", path, "ro" if readonly else "rw"))

        os_ = types.SimpleNamespace(stat=mock.Mock(side_effect=OSError(2)), mount=mount,
                                    umount=lambda path: self.calls.append(("umount", path)))
        board = types.SimpleNamespace(sdcard=sdcard)
        patches = [mock.patch.dict(sys.modules, {"board_peripherals": board}), mock.patch.object(self.places, "os", os_)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.places.mount_drive = lambda write=False: False

    def test_an_app_closing_leaves_the_services_mount(self):
        service = object()
        self.places.hold(service)
        app = _Scope()
        self.places.hold(app)
        self.assertEqual(self.places.holders(), 2)
        app.close()
        self.assertEqual(self.calls, [("mount", "/sd", "ro")])
        self.places.release(service)
        self.assertEqual(self.calls, [("mount", "/sd", "ro"), ("umount", "/sd")])
        self.assertEqual(self.places.holders(), 0)

    def test_a_writer_remounts_and_tells_the_others(self):
        told = []
        service = object()
        self.places.hold(service, on_remount=lambda: told.append("service"))
        app = _Scope()
        self.places.hold(app, write=True, on_remount=lambda: told.append("app"))
        self.assertEqual(self.calls, [("mount", "/sd", "ro"), ("umount", "/sd"), ("mount", "/sd", "rw")])
        self.assertEqual(told, ["service"])
        self.places.hold(_Scope(), write=True)  # already writable: no remount
        self.assertEqual(len(self.calls), 3)

    def test_the_last_writer_leaving_makes_it_read_only_again(self):
        told = []
        service = object()
        self.places.hold(service, on_remount=lambda: told.append("service"))
        app = _Scope()
        self.places.hold(app, write=True)
        del self.calls[:]
        app.close()
        self.assertEqual(self.calls, [("umount", "/sd"), ("mount", "/sd", "ro")])
        self.assertEqual(told, ["service", "service"])
        self.assertEqual(self.places.holders(), 1)

    def test_a_writer_staying_keeps_it_writable(self):
        service = object()
        self.places.hold(service, write=True)
        app = _Scope()
        self.places.hold(app, write=True)
        del self.calls[:]
        app.close()
        self.assertEqual(self.calls, [])

    def test_a_card_put_in_later_is_mounted_for_the_next_holder(self):
        self.cards = []
        service = object()
        self.assertEqual(self.places.hold(service), (False, False))
        self.cards = [_SpiCard()]
        held = self.places.hold(_Scope())
        self.assertIs(held[0], self.cards[0])
        self.assertEqual(self.calls, [("mount", "/sd", "ro")])

    def test_releasing_twice_or_unknown_does_nothing(self):
        service = object()
        self.places.release(service)
        self.places.hold(service)
        self.places.hold(service)
        self.assertEqual(self.places.holders(), 1)
        self.places.release(service)
        self.places.release(service)
        self.assertEqual(self.calls, [("mount", "/sd", "ro"), ("umount", "/sd")])


class WhereTest(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name.replace("\\", "/")

    def tearDown(self):
        self.tmp.cleanup()

    def _computer(self):
        places = _places(_data(True, self.home + "/appdata"))
        folders = {"music": self.home + "/Music", "pictures": self.home + "/Pictures",
                   "documents": self.home + "/Documents", "videos": self.home + "/Videos"}
        places.userfolders = types.SimpleNamespace(folder=folders.__getitem__)
        return places

    def test_a_computer_answers_the_persons_own_folders(self):
        places = self._computer()
        with mock.patch.object(places, "_home", lambda: self.home):
            self.assertEqual(places.folders("music"), [self.home + "/Music"])
            self.assertEqual(places.folders("photos"), [self.home + "/Pictures/OmniPython"])
            self.assertEqual(places.folders("soundfonts"), [self.home + "/Documents/OmniPython/soundfonts"])
            self.assertNotIn("/sd", places.where_text("music"))

    def test_a_computer_still_reads_the_old_folders_and_never_writes_them(self):
        places = self._computer()
        os.makedirs(self.home + "/soundfonts")
        os.makedirs(self.home + "/appdata/soundfonts")
        with mock.patch.object(places, "_home", lambda: self.home):
            self.assertEqual(places.labelled("soundfonts"), [
                ("folder", self.home + "/Documents/OmniPython/soundfonts"),
                ("old", self.home + "/soundfonts"),
                ("old", self.home + "/appdata/soundfonts")])
            self.assertEqual(places.write_folder("soundfonts"), self.home + "/Documents/OmniPython/soundfonts")
            self.assertEqual(places.where_text("soundfonts"), places.shown(self.home + "/Documents/OmniPython/soundfonts"))

    def test_windows_messages_use_backslashes(self):
        places = self._computer()
        with mock.patch.object(places.sys, "platform", "win32"):
            self.assertEqual(places.shown("C:/Users/ana/Music"), "C:\\Users\\ana\\Music")

    def test_a_board_looks_at_the_drive_only_while_one_is_mounted(self):
        places = _places(_data(False, "/data"))
        mounted = {"/usb"}
        with mock.patch.object(places, "_exists", lambda p: p in mounted):
            self.assertEqual(places.folders("music"), ["/usb/music", "/sd/music", "/music", "/data/music"])
            mounted.clear()
            self.assertEqual(places.folders("music"), ["/sd/music", "/music", "/data/music"])
            self.assertEqual(places.where_text("music"), "/sd/music, /music or /data/music")

    def test_a_browser_page_uses_its_own_filesystem(self):
        places = _places(_data(False, "/data"))
        with mock.patch.object(places.sys, "platform", "webassembly"):
            self.assertEqual(places.folders("models"), ["/models", "/data/models"])
            self.assertIs(places.mount_card(), False)


class CardUnavailableTest(unittest.TestCase):
    """What mount_card says when the board's sdcard() raises."""

    def _say(self, error):
        places = _places()

        def sdcard():
            raise error

        os_ = types.SimpleNamespace(stat=mock.Mock(side_effect=OSError(2)))
        said = []
        with mock.patch.dict(sys.modules, {"board_peripherals": types.SimpleNamespace(sdcard=sdcard)}), \
                mock.patch.object(places, "os", os_), mock.patch("builtins.print", lambda *a: said.append(" ".join(map(str, a)))):
            got = places.mount_card()
        return got, said

    def test_a_slot_held_by_another_card_says_in_use(self):
        got, said = self._say(OSError(16, "the SD slot is held by a card from an earlier sdcard(): call deinit() on that one first"))
        self.assertIs(got, False)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("the SD card is in use by another program"))
        self.assertIn("deinit()", said[0])
        self.assertNotIn("no SD card", said[0])

    def test_a_missing_card_still_says_no_card(self):
        got, said = self._say(OSError(263, "ESP_ERR_TIMEOUT"))
        self.assertIs(got, False)
        self.assertTrue(said[0].startswith("no SD card:"))


class CardMessageTest(unittest.TestCase):
    def test_a_card_that_never_answers_says_no_card(self):
        places = _places()
        for code in (16, 110, 116):
            self.assertTrue(places._card_failure(OSError(code)).startswith("No SD card answered"))

    def test_other_mount_failures_keep_their_error(self):
        places = _places()
        self.assertEqual(places._card_failure(OSError(19)), "SD card didn't mount: 19")
        self.assertIn("bad fs", places._card_failure(ValueError("bad fs")))


class DriveTest(unittest.TestCase):
    def _mount(self, running=True, found=True, card=None):
        places = _places()
        drive_dev = object()
        core = types.SimpleNamespace(running=lambda: running,
                                     find=lambda custom_match=None: drive_dev if found else None)
        class Drive(tuple):
            match = None

            def __new__(cls, dev):
                return tuple.__new__(cls, ("drive", dev))

        msc = types.SimpleNamespace(Drive=Drive)
        usb = types.ModuleType("usb")
        host = types.ModuleType("usb.host")
        usb.core, usb.host, host.msc = core, host, msc
        board = types.SimpleNamespace(sdcard=lambda: card or _SpiCard())
        calls = []
        os_ = types.SimpleNamespace(stat=mock.Mock(side_effect=OSError(2)),
                                    mount=lambda dev, path, readonly=True: calls.append(("mount", path)),
                                    umount=lambda path: calls.append(("umount", path)))
        modules = {"usb": usb, "usb.core": core, "usb.host": host, "usbdev.host.msc": msc, "board_peripherals": board}
        scope = _Scope()
        with mock.patch.dict(sys.modules, modules), mock.patch.object(places, "os", os_):
            held = places.hold(scope)
            scope.close()
        return held, calls

    def test_a_drive_and_a_card_mount_and_unmount_with_the_app(self):
        held, calls = self._mount()
        self.assertEqual(held[1][0], "drive")
        self.assertEqual(calls, [("mount", "/sd"), ("mount", "/usb"), ("umount", "/usb"), ("umount", "/sd")])

    def test_no_drive_is_looked_for_while_the_host_is_stopped(self):
        held, calls = self._mount(running=False)
        self.assertIs(held[1], False)
        self.assertEqual(calls, [("mount", "/sd"), ("umount", "/sd")])

    def test_a_card_that_is_the_usb_drive_isnt_mounted_twice(self):
        class _UsbDrive(_HostCard):
            pass

        held, calls = self._mount(card=_UsbDrive())
        self.assertIs(held[1], False)
        self.assertEqual(calls, [("mount", "/sd"), ("umount", "/sd")])


class UserFoldersTest(unittest.TestCase):
    def setUp(self):
        self.uf = _load("userfolders", {})

    def test_linux_reads_user_dirs(self):
        text = 'XDG_MUSIC_DIR="$HOME/Musik"\nXDG_VIDEOS_DIR="$HOME/"\n'
        env = {"HOME": "/home/ana"}.get
        self.assertEqual(self.uf.folder("music", "linux", env, lambda p: text), "/home/ana/Musik")
        self.assertEqual(self.uf.folder("videos", "linux", env, lambda p: text), "/home/ana/Videos")

    def test_linux_without_user_dirs(self):
        def missing(path):
            raise OSError(2)

        self.assertEqual(self.uf.folder("documents", "linux", {"HOME": "/home/ana"}.get, missing), "/home/ana/Documents")

    def test_macos_and_android(self):
        self.assertEqual(self.uf.folder("videos", "darwin", {"HOME": "/Users/ana"}.get), "/Users/ana/Movies")
        self.assertEqual(self.uf.folder("music", "android", {}.get), "/storage/emulated/0/Music")

    def test_an_unknown_folder_is_refused(self):
        with self.assertRaises(ValueError):
            self.uf.folder("downloads", "linux", {"HOME": "/h"}.get)


if __name__ == "__main__":
    unittest.main()
