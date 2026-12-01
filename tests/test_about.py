# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""About's facts leave out what a platform can't say, and its credits follow the repository's notices."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


facts = _load("about_facts", "apps/about/facts.py")


class FactsTest(unittest.TestCase):
    def test_a_board_row_with_no_answer_is_not_there(self):
        rows = facts.board_rows({"board": None, "cpu": "ESP32-S3", "mhz": 240}, "kitchen")
        self.assertEqual(rows, [("Name", "kitchen"), ("Chip", "ESP32-S3, 240 MHz")])

    def test_firmware_rows_name_only_what_is_known(self):
        rows = dict(facts.firmware_rows({"python": "MicroPython 1.30.0", "built": None}))
        self.assertEqual(rows["Python"], "MicroPython 1.30.0")
        self.assertNotIn("Built", rows)

    def test_no_address_means_no_address_row(self):
        self.assertNotIn("Address", dict(facts.network_rows(None)))
        self.assertEqual(dict(facts.network_rows("192.168.1.5"))["Address"], "192.168.1.5")

    def test_sizes(self):
        self.assertEqual(facts.size(512 * 1024), "512 KB")
        self.assertEqual(facts.size(7880000), "7.88 MB")
        self.assertEqual(facts.size(3000000000), "3.00 GB")

    def test_a_wrapped_paragraph_is_joined_and_a_list_is_not(self):
        self.assertEqual(facts.reflow("one\ntwo\n\nthree"), "one two\n\nthree")
        self.assertEqual(facts.reflow("Fonts\n    KoHo\n    Bold"), "Fonts\n    KoHo\n    Bold")

    def test_the_installed_packages_are_ours(self):
        names = [n for n, _ in facts.packages()]
        self.assertEqual(names, sorted(names, key=str.lower))
        self.assertNotIn("pip", names)

    def test_a_computer_is_not_a_board(self):
        self.assertFalse(facts.on_board())
        self.assertEqual(facts.notices(), [])


class _Module:
    """A stand-in for a module, put in sys.modules for one test."""

    def __init__(self, **attrs):
        self.__dict__.update(attrs)


class RecordTest(unittest.TestCase):
    """About asks omip's record and the firmware first, as a board with both has them."""

    def setUp(self):
        self.saved = {name: sys.modules.get(name) for name in ("omip", "firmware_info")}
        self.addCleanup(self._restore)

    def _restore(self):
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def record(self, versions):
        sys.modules["omip"] = _Module(versions=lambda: dict(versions))

    def test_omnipython_comes_from_the_record_first(self):
        self.record({"omnipython": "0.8.2", "bledev": ""})
        self.assertEqual(facts.omnipython_version(), "0.8.2")

    def test_an_unknown_version_in_the_record_is_left_out(self):
        self.record({"omnipython": "0.8.2", "bledev": ""})
        self.assertEqual(facts.recorded_versions(), {"omnipython": "0.8.2"})

    def test_an_omip_without_a_record_gives_nothing(self):
        sys.modules["omip"] = _Module()
        self.assertEqual(facts.recorded_versions(), {})

    def test_a_board_lists_the_record_before_any_import(self):
        self.record({"omnipython": "0.8.2", "requests": "1.1.1"})
        self.assertEqual(facts._board_packages()["requests"], "1.1.1")

    def test_the_firmwares_notices(self):
        notices = [("OmniPython firmware", "Ours"), ("MicroPython", "MIT")]
        sys.modules["firmware_info"] = _Module(notices=lambda: list(notices))
        self.assertEqual(facts.firmware_notices(), notices)

    def test_no_firmware_notices_on_a_firmware_without_them(self):
        sys.modules["firmware_info"] = None  # an import of it raises ImportError
        self.assertEqual(facts.firmware_notices(), [])


class FolderTest(unittest.TestCase):
    """One listing of a folder gives both its version and its licence."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(self._clean)
        os.mkdir(os.path.join(self.root, "aboutpkg"))
        with open(os.path.join(self.root, "aboutpkg", "__init__.py"), "w") as f:
            f.write('__version__ = "1.2.3"\n')
        with open(os.path.join(self.root, "aboutpkg", "LICENSE"), "w") as f:
            f.write("MIT License\n")
        sys.path.insert(0, self.root)

    def _clean(self):
        sys.path.remove(self.root)
        sys.modules.pop("aboutpkg", None)
        for name in os.listdir(os.path.join(self.root, "aboutpkg")):
            os.remove(os.path.join(self.root, "aboutpkg", name))
        os.rmdir(os.path.join(self.root, "aboutpkg"))
        os.rmdir(self.root)

    def test_a_package_with_no_record_is_imported_and_forgotten(self):
        self.assertEqual(facts.folder_facts(self.root, "aboutpkg", True, {}), ("1.2.3", "MIT License"))
        self.assertNotIn("aboutpkg", sys.modules)

    def test_a_package_the_record_knows_is_not_imported(self):
        self.assertEqual(facts.folder_facts(self.root, "aboutpkg", True, {"aboutpkg": "1.2.3"}), (None, "MIT License"))

    def test_an_app_folder_gives_only_its_licence(self):
        self.assertEqual(facts.folder_facts(self.root, "aboutpkg", False, {}), (None, "MIT License"))

    def test_without_known_nothing_is_imported(self):
        self.assertEqual(facts.folder_facts(self.root, "aboutpkg", True), (None, "MIT License"))


class FontTest(unittest.TestCase):
    def test_a_font_for_each_size(self):
        tool = _load("about_make_fonts", "apps/about/tools/make_fonts.py")
        with open(os.path.join(ROOT, "apps", "about", "__init__.py"), encoding="utf-8") as f:
            self.assertIn("_SIZES = %r" % (tool.SIZES,), f.read())
        for size in tool.SIZES:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "apps", "about", "fonts", "latin1_%d.bin" % size)), size)


class CreditsTest(unittest.TestCase):
    def test_credits_follow_the_notices(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "about_credits.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_apps_notice_reaches_the_credits(self):
        credits = _load("about_credits_data", "apps/about/credits.py")
        text = "\n".join(t for _, t in credits.SECTIONS)
        for name in os.listdir(os.path.join(ROOT, "apps")):
            path = os.path.join(ROOT, "apps", name, "NOTICE")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    self.assertIn(f.read().strip().rsplit("\n\n", 1)[-1], text, name)


if __name__ == "__main__":
    unittest.main()
