# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""An app's package.json gives the sha256 of each file it downloads, so omip
fetches it once.

    python -m unittest tests.test_app_packages
"""

import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("app_packages", os.path.join(ROOT, "tools", "app_packages.py"))
app_packages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(app_packages)

KIT = "https://example.com/kit.sf2"


class DownloadHashes(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="app-packages-")
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def write_package(self, body):
        with open(os.path.join(self.folder, "package.json"), "w", encoding="utf-8") as f:
            json.dump(body, f)

    def test_a_url_already_hashed_is_not_downloaded(self):
        self.write_package({"urls": [["kit.sf2", KIT]], "url_hashes": [["kit.sf2", "ab" * 32]]})
        with mock.patch.object(app_packages, "url_sha256", side_effect=AssertionError("downloaded")):
            self.assertEqual(app_packages.download_hashes(self.folder, [("kit.sf2", KIT)]), [["kit.sf2", "ab" * 32]])

    def test_a_new_or_changed_url_is_downloaded_and_hashed(self):
        self.write_package({"urls": [["kit.sf2", KIT]], "url_hashes": [["kit.sf2", "ab" * 32]]})
        served = mock.MagicMock()
        served.__enter__.return_value.read.side_effect = [b"abc", b""]
        with mock.patch.object(app_packages.urllib.request, "urlopen", return_value=served):
            got = app_packages.download_hashes(self.folder, [("kit.sf2", "https://example.com/kit-2.sf2")])
        self.assertEqual(got, [["kit.sf2", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"]])


class Programs(unittest.TestCase):
    """A program in programs/ is copied from the repository, never published."""

    def test_no_program_is_published(self):
        programs = sorted(name for name in os.listdir(os.path.join(ROOT, "programs"))
                          if os.path.isdir(os.path.join(ROOT, "programs", name)))
        self.assertIn("backline", programs)
        for name in programs:
            self.assertFalse(os.path.exists(os.path.join(ROOT, "programs", name, "package.json")), name)
        with open(os.path.join(ROOT, "apps", "package.json"), encoding="utf-8") as f:
            bundle = [dep for dep, _ in json.load(f)["deps"]]
        with open(os.path.join(ROOT, "apps", "pyproject.toml"), encoding="utf-8") as f:
            pyproject = f.read()
        for name in programs:
            self.assertNotIn(OWN + "apps/" + name, bundle)
            self.assertNotIn('"apps.%s"' % name.replace("-", "_"), pyproject)
            self.assertFalse(os.path.exists(os.path.join(ROOT, "apps", name)), name)


class Minimums(unittest.TestCase):
    """A library that calls something only a newer endpointkit has says so on the index."""

    def test_every_library_that_imports_endpointkit_gives_its_oldest_release(self):
        with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
            libraries = json.load(f)["libraries"]
        self.assertEqual(libraries["appkit"]["minimums"], {"endpointkit": app_packages.MINIMUMS["endpointkit"]})
        for name, body in libraries.items():
            if "endpointkit" in body["deps"]:
                self.assertEqual(body.get("minimums"), {"endpointkit": app_packages.MINIMUMS["endpointkit"]}, name)
            else:
                self.assertNotIn("minimums", body, name)

    def test_the_status_bars_spread_poll_is_what_sets_the_floor(self):
        # Registry.poll(spread=n) came in endpointkit 0.9.1.dev6.
        with open(os.path.join(ROOT, "lib", "appkit", "bar.py"), encoding="utf-8") as f:
            self.assertIn("spread=", f.read())
        self.assertEqual(app_packages.MINIMUMS["endpointkit"], "0.9.1.dev6")


class Namespace(unittest.TestCase):
    """applibs' subpackages each install on their own, and an app lists the ones it imports."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="app-packages-")
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def imports(self, text):
        path = os.path.join(self.folder, "app.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return app_packages.imported([path])

    def test_each_subpackage_of_applibs_is_a_library(self):
        self.assertIn("applibs.ui", app_packages.LIBS)
        self.assertIn("applibs.app", app_packages.LIBS)
        self.assertNotIn("applibs", app_packages.LIBS)
        self.assertEqual(app_packages.lib_folder("applibs.ui"), os.path.join(ROOT, "lib", "applibs", "ui"))

    def test_applibs_has_no_init_for_two_packages_to_share(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "lib", "applibs", "__init__.py")))

    def test_every_way_of_importing_a_subpackage_names_it(self):
        self.assertEqual(self.imports("from applibs.ui import busy\n"), {"applibs.ui"})
        self.assertEqual(self.imports("from applibs import ui, app\n"), {"applibs.ui", "applibs.app"})
        self.assertEqual(self.imports("import applibs.app.openwith\n"), {"applibs.app"})
        self.assertEqual(self.imports("from touchkit.ui import Palette\n"), {"touchkit"})

    def test_an_app_that_imports_a_subpackage_lists_only_that_one(self):
        os.mkdir(os.path.join(self.folder, "demo"))
        with open(os.path.join(self.folder, "demo", "app.py"), "w", encoding="utf-8") as f:
            f.write("from applibs import ui\n")
        deps, _, _, libraries = app_packages.needs_and_libraries(os.path.join(self.folder, "demo"))
        # applibs.ui, and what it imports in turn, but not applibs.app.
        self.assertIn("applibs.ui", libraries)
        self.assertNotIn("applibs.app", libraries)
        self.assertIn([app_packages.APPLIBS, "latest"], deps)

    def test_the_index_is_told_what_each_subpackage_needs(self):
        with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
            libraries = json.load(f)["libraries"]
        self.assertIn("applibs.ui", libraries)
        self.assertIn("applibs.app", libraries)


OWN = "github:PyDevices/apps/"


def _installed(spec, seen=None):
    """The board paths that omip puts this repository's files at when it
    installs *spec*, an app's ``github:`` address, following the deps that
    are in this repository. A package with a ``target`` lands in that folder
    beside ``/lib``, as omip places it."""
    seen = set() if seen is None else seen
    if spec in seen or not spec.startswith(OWN):
        return set()
    seen.add(spec)
    path = os.path.join(ROOT, *spec[len(OWN) :].split("/"))
    if not path.endswith(".json"):
        path = os.path.join(path, "package.json")
    with open(path, encoding="utf-8") as f:
        body = json.load(f)
    folder = "/" + body["target"] if body.get("target") else "/lib"
    out = {folder + "/" + dest for dest, _ in body.get("urls", ())}
    for dep, _version in body.get("deps", ()):
        out |= _installed(dep, seen)
    return out


class AppsFolderInit(unittest.TestCase):
    """Any one app, installed on its own, brings the apps folder's __init__.py:
    CircuitPython can't write it at boot while its drive is mounted."""

    def test_every_app_installs_the_apps_folders_init(self):
        for name in app_packages.apps():
            with self.subTest(app=name):
                self.assertIn("/apps/__init__.py", _installed(OWN + "apps/" + name))

    def test_the_init_it_installs_is_the_apps_folders_own(self):
        with open(os.path.join(ROOT, "apps", app_packages.APPS_INIT + ".json"), encoding="utf-8") as f:
            body = json.load(f)
        self.assertEqual(body["target"], "apps")
        self.assertEqual(body["urls"], [["__init__.py", "__init__.py"]])
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "apps", "__init__.py")))


class Small(unittest.TestCase):
    """apps-small, for a board with less than 16 MB of flash, holds every app
    under 100 KB and the two named anyway, and its list says so."""

    def test_the_list_follows_the_rule(self):
        for name in app_packages.apps():
            if not app_packages.in_bundle(name):
                continue
            size = app_packages.folder_size(name)
            wanted = size < app_packages.SMALL_LIMIT or name in app_packages.SMALL_ANYWAY
            with self.subTest(app=name, size=size):
                self.assertEqual(name in app_packages.SMALL, wanted)

    def test_the_package_installs_the_list_and_the_folders_init(self):
        with open(os.path.join(ROOT, "apps", app_packages.SMALL_PACKAGE + ".json"), encoding="utf-8") as f:
            body = json.load(f)
        self.assertEqual(body["target"], "apps")
        self.assertEqual(body["urls"], [["__init__.py", "__init__.py"]])
        self.assertEqual([dep for dep, _ in body["deps"]], [OWN + "apps/" + name for name in sorted(app_packages.SMALL)])

    def test_every_app_in_it_is_in_the_full_bundle(self):
        with open(os.path.join(ROOT, "apps", "package.json"), encoding="utf-8") as f:
            bundle = {dep for dep, _ in json.load(f)["deps"]}
        for name in app_packages.SMALL:
            self.assertIn(OWN + "apps/" + name, bundle)
