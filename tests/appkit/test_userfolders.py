# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.userfolders on Windows: an account whose Music folder isn't on disk.

    python -m unittest discover -s tests/appkit -p test_userfolders.py

Windows answers SHGetKnownFolderPath with ERROR_FILE_NOT_FOUND (0x80070002)
for a folder that's set up but not on disk, unless asked not to verify it.
The stand-in below does the same.
"""

import ctypes
import importlib.util
import os
import sys
import unittest
from unittest import mock

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib")
_spec = importlib.util.spec_from_file_location("userfolders_under_test", os.path.join(_LIB, "applibs", "app", "userfolders.py"))
userfolders = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(userfolders)

KF_FLAG_DONT_VERIFY = 0x4000


class _Shell32:
    """A Music folder that isn't on disk."""

    def __init__(self):
        self.flags = []

    def SHGetKnownFolderPath(self, guid, flags, token, out):
        self.flags.append(flags)
        if not flags & KF_FLAG_DONT_VERIFY:
            return 0x80070002 - 0x100000000  # a negative HRESULT, as ctypes returns it
        out._obj.value = "C:\\Users\\someone\\Music"
        return 0


class _Ole32:
    def CoTaskMemFree(self, pointer):
        pass


class _Windll:
    def __init__(self):
        self.shell32 = _Shell32()
        self.ole32 = _Ole32()


class MissingMusicFolder(unittest.TestCase):
    def test_a_folder_not_on_disk_still_has_a_path(self):
        windll = _Windll()
        with mock.patch.object(ctypes, "windll", windll, create=True), mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(userfolders.folder("music", getenv=lambda name: None), "C:/Users/someone/Music")
        self.assertEqual(windll.shell32.flags, [KF_FLAG_DONT_VERIFY])

    def test_other_failures_still_raise(self):
        windll = _Windll()
        windll.shell32.SHGetKnownFolderPath = lambda guid, flags, token, out: 0x80004005 - 0x100000000
        with mock.patch.object(ctypes, "windll", windll, create=True), mock.patch.object(sys, "platform", "win32"):
            with self.assertRaises(OSError):
                userfolders.folder("music", getenv=lambda name: None)


if __name__ == "__main__":
    unittest.main()
