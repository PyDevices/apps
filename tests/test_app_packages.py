# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""An app's package.json gives the sha256 of each file it downloads, so omip
fetches it once.

    python -m unittest tests.test_app_packages
"""

import importlib.util
import io
import json
import os
import re
import shutil
import tempfile
import tomllib
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("app_packages", os.path.join(ROOT, "tools", "app_packages.py"))
app_packages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(app_packages)


def version_key(version):
    """Sort development releases, release candidates, and finals."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\.dev(\d+)|rc(\d+))?", version)
    if not match:
        raise ValueError("not a supported release version: %r" % version)
    major, minor, patch, dev, rc = match.groups()
    if dev is not None:
        stage = (0, int(dev))
    elif rc is not None:
        stage = (1, int(rc))
    else:
        stage = (2, 0)
    return (int(major), int(minor), int(patch), stage)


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

    def test_libraries_give_the_minimums_for_the_index_packages_they_import(self):
        with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
            libraries = json.load(f)["libraries"]
        minimums = libraries["applibs.app"]["minimums"]
        self.assertEqual(minimums["endpointkit"], app_packages.MINIMUMS["endpointkit"])
        expected_families = {
            "appdev", "audiodev", "boarddev", "displaydev", "hmilink", "medialink",
            "multimer", "omnipython", "wifi_manager",
        }
        self.assertEqual(expected_families - minimums.keys(), set())
        unfloored = set(app_packages.LIBS)
        for name, body in libraries.items():
            expected = {dep: app_packages.MINIMUMS[dep] for dep in body["deps"] if dep not in unfloored}
            self.assertEqual(body.get("minimums", {}), expected, name)

    def test_the_status_bars_spread_poll_is_what_sets_the_floor(self):
        # endpointkit.providers came in endpointkit 0.9.1rc4.
        with open(os.path.join(ROOT, "lib", "applibs", "ui", "bar.py"), encoding="utf-8") as f:
            self.assertIn("spread=", f.read())
        self.assertGreaterEqual(version_key(app_packages.MINIMUMS["endpointkit"]), version_key("0.9.1rc4"))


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
        self.assertEqual(self.imports("from applibs.ui.look import Palette\n"), {"applibs.ui"})

    def test_an_app_that_imports_a_subpackage_lists_only_that_one(self):
        os.mkdir(os.path.join(self.folder, "demo"))
        with open(os.path.join(self.folder, "demo", "app.py"), "w", encoding="utf-8") as f:
            f.write("from applibs import program\n")
        deps, _, _, libraries = app_packages.needs_and_libraries(os.path.join(self.folder, "demo"))
        # applibs.program imports none of the others, so it comes alone.
        self.assertEqual(libraries, ["applibs.program"])
        self.assertIn([app_packages.APPLIBS, ">=" + app_packages.APPLIBS_FLOOR], deps)

    def test_the_index_is_told_what_each_subpackage_needs(self):
        with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
            libraries = json.load(f)["libraries"]
        self.assertIn("applibs.ui", libraries)
        self.assertIn("applibs.app", libraries)


OWN = "github:PyDevices/apps/"


class ReleasePackages(unittest.TestCase):
    def test_httpserver_apps_require_the_omnipython_release_that_ships_it(self):
        for name in ("camera", "spotify"):
            with self.subTest(app=name):
                folder = os.path.join(ROOT, "apps", name)
                deps = json.loads(app_packages.render(folder))["deps"]
                self.assertEqual(
                    [dep for dep in deps if dep[0] in ("httpserver", "omnipython")],
                    [["omnipython", ">=" + app_packages.MINIMUMS["omnipython"]]],
                )
                # httpserver first ships in 0.11.0.
                self.assertGreaterEqual(version_key(app_packages.MINIMUMS["omnipython"]), version_key("0.11.0"))

    def test_applibs_requires_the_omnipython_core_it_imports_from(self):
        # The Bluetooth Forget action needs the HID provider hook from 0.11.1.dev2.
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
            project = tomllib.load(f)["project"]
        self.assertEqual(project["dependencies"], ["omnipython>=" + app_packages.MINIMUMS["omnipython"] + ",<0.12"])
        self.assertGreaterEqual(version_key(app_packages.MINIMUMS["omnipython"]), version_key("0.11.1.dev2"))
        self.assertGreaterEqual(version_key(app_packages.FLOORS[app_packages.DESKTOP]), version_key("0.11.1.dev2"))
        # The large packages stay optional.
        self.assertEqual(
            project["optional-dependencies"]["apps"],
            ["omnipython-desktop>=" + app_packages.FLOORS[app_packages.DESKTOP] + ",<0.12", app_packages.LVGL],
        )

    def test_apps_wheel_requires_the_supported_omnipython_series(self):
        requirements = tomllib.loads(app_packages.render_pyproject())["project"]["dependencies"]
        for dist in (app_packages.OMNIPYTHON, app_packages.DESKTOP):
            with self.subTest(dist=dist):
                self.assertIn(dist + ">=" + app_packages.FLOORS[dist] + ",<0.12", requirements)

    def test_setup_requires_the_wifi_manager_that_serves_a_captive_hotspot(self):
        # start_hotspot(captive=True) came in 0.10.0rc35.
        with open(os.path.join(ROOT, "apps", "setup", "package.json"), encoding="utf-8") as f:
            floor = dict(json.load(f)["deps"])["wifi_manager"]
        self.assertTrue(floor.startswith(">="), floor)
        self.assertGreaterEqual(version_key(floor[2:]), version_key("0.10.0rc35"))

    def test_an_app_declares_its_input_audio_and_link_families(self):
        folder = os.path.join(ROOT, "apps", "link")
        deps = dict(json.loads(app_packages.render(folder))["deps"])
        for package in ("audiodev", "medialink", "multimer", "omnipython"):
            self.assertEqual(deps[package], ">=" + app_packages.MINIMUMS[package])

    def test_apps_ask_for_the_bundle_and_outside_deps_as_floors(self):
        for name in app_packages.apps():
            path = os.path.join(ROOT, "apps", name, "package.json")
            with open(path, encoding="utf-8") as f:
                body = json.load(f)
            bundle = dict(body["deps"]).get("applibs")
            self.assertEqual(bundle, ">=" + app_packages.APPLIBS_FLOOR if body.get("applibs") else None, name)
            for dep, ref in body["deps"]:
                if dep.startswith(OWN):
                    self.assertEqual(ref, "main", dep)
                    self.assertTrue(_installed(dep), dep)
                elif dep != "applibs":
                    self.assertEqual(ref, ">=" + app_packages.MINIMUMS[dep], dep)

    def test_a_release_leaves_the_applibs_floor_alone(self):
        # VERSION moves on every release; the floor doesn't unless told to.
        self.assertNotEqual(app_packages.APPLIBS_FLOOR, "")
        with open(os.path.join(ROOT, "apps", "pyproject.toml"), encoding="utf-8") as f:
            self.assertIn('"omnipython-applibs>=%s"' % app_packages.APPLIBS_FLOOR, f.read())
        with mock.patch.object(app_packages, "VERSION", "9.9.9"):
            text = app_packages.render_pyproject()
        self.assertIn('version = "9.9.9"', text)
        self.assertIn('"omnipython-applibs>=%s"' % app_packages.APPLIBS_FLOOR, text)
        self.assertNotIn("omnipython-applibs==", text)

    def test_applibs_floor_flag_raises_the_floor_and_what_names_it(self):
        original = app_packages.FLOORS
        self.addCleanup(app_packages.use_floors, original)
        updates = app_packages.floor_overrides([], "0.3.1rc2")
        self.assertEqual(updates, {"omnipython-applibs": "0.3.1rc2"})
        app_packages.use_floors(original | updates)
        self.assertIn('"omnipython-applibs>=0.3.1rc2"', app_packages.render_pyproject())
        clock = json.loads(app_packages.render(os.path.join(ROOT, "apps", "clock")))
        self.assertIn(["applibs", ">=0.3.1rc2"], clock["deps"])
        legacy = dict(app_packages.dependency_copies())[os.path.join(ROOT, "APPLIBS_FLOOR")]
        self.assertEqual(legacy, "0.3.1rc2\n")

    def test_prepare_release_inputs_left_unset_ask_for_no_floor(self):
        self.assertEqual(app_packages.release_floor_inputs(io.StringIO('null\n"0.3.1"\n')),
                         ["omnipython-applibs=0.3.1"])
        self.assertEqual(app_packages.release_floor_inputs(io.StringIO('"a=1 b=2"\nnull\n')),
                         ["a=1", "b=2"])
        self.assertEqual(app_packages.release_floor_inputs(io.StringIO('""\n""\n')), [])

    def test_floor_at_capped_release_is_rejected_even_for_a_candidate(self):
        with mock.patch.object(app_packages, "packages") as render:
            with self.assertRaisesRegex(SystemExit, "must be below its CI ceiling"):
                app_packages.main(["--floor", "omnipython-desktop=0.12.0rc1"])
            render.assert_not_called()

    def test_ci_reads_raised_floors_without_generating_workflows(self):
        original = app_packages.FLOORS
        self.addCleanup(app_packages.use_floors, original)
        app_packages.use_floors(original | {"omnipython": "0.11.1.dev4", "omnipython-desktop": "0.11.1.dev4"})
        with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            app_packages.main(["--ci-env"])
        requirements = dict(line.split("=", 1) for line in output.getvalue().splitlines())
        self.assertEqual(requirements["OMNIPYTHON_REQUIREMENT"], "omnipython>=0.11.1.dev4,<0.12")
        self.assertEqual(requirements["DESKTOP_REQUIREMENT"], "omnipython-desktop>=0.11.1.dev4,<0.12")
        for path, _ in app_packages.dependency_copies():
            self.assertFalse(os.path.relpath(path, ROOT).startswith(".github/workflows/"), path)

    def test_check_rejects_stale_pyproject_floor(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "pyproject.toml")
            expected = dict(app_packages.dependency_copies())[os.path.join(ROOT, "pyproject.toml")]
            with open(path, "w", encoding="utf-8") as f:
                f.write(expected.replace("omnipython-desktop>=", "omnipython-desktop=="))
            with mock.patch.object(app_packages, "packages", return_value=[(path, expected)]):
                with self.assertRaisesRegex(SystemExit, "out of date: .*pyproject.toml"):
                    app_packages.main(["--check"])

    def test_check_rejects_an_app_planted_with_a_latest_applibs_dependency(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "package.json")
            expected = app_packages.render(os.path.join(ROOT, "apps", "clock"))
            wrong = json.loads(expected)
            next(dep for dep in wrong["deps"] if dep[0] == "applibs")[1] = "latest"
            with open(path, "w", encoding="utf-8") as f:
                json.dump(wrong, f)
            with mock.patch.object(app_packages, "packages", return_value=[(path, expected)]):
                with self.assertRaisesRegex(SystemExit, "out of date: .*package.json"):
                    app_packages.main(["--check"])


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


class AppJsonValidation(unittest.TestCase):
    """Every app.json satisfies apps/app.schema.json and its folder's files."""

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="app-json-")
        self.addCleanup(shutil.rmtree, self.top, ignore_errors=True)
        self.schema = app_packages.load_app_schema()
        self.icons = app_packages.icon_names()

    def make_app(self, folder_name, info, *, init=True, files=()):
        folder = os.path.join(self.top, folder_name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "app.json"), "w", encoding="utf-8") as f:
            json.dump(info, f)
        if init:
            with open(os.path.join(folder, "__init__.py"), "w", encoding="utf-8") as f:
                f.write("def main(scope):\n    pass\n")
        for rel in files:
            path = os.path.join(folder, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("")
        return folder

    def validate(self, folder, icons=None):
        use_icons = self.icons if icons is None else icons
        return app_packages.validate_app_json(folder, schema=self.schema, icons=use_icons, root=self.top)

    def test_every_real_app_and_program_passes(self):
        self.assertIsNotNone(self.icons, "icons package should be found for validation")
        self.assertEqual(app_packages.validate_all_app_jsons(ROOT), [])
        self.assertNotIn("app.schema.json", app_packages.apps())
        with open(os.path.join(ROOT, "apps", "package.json"), encoding="utf-8") as f:
            self.assertNotIn("app.schema.json", f.read())
        with open(os.path.join(ROOT, "apps", "pyproject.toml"), encoding="utf-8") as f:
            self.assertNotIn("app.schema.json", f.read())

    def test_unknown_key_is_refused(self):
        folder = self.make_app("demo", {"name": "demo", "title": "Demo", "icon": "home", "colour": "#112233"})
        errors = self.validate(folder)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"colour"', errors[0])
        self.assertIn("allowed:", errors[0])
        self.assertIn("color", errors[0])

    def test_bad_color_is_refused(self):
        folder = self.make_app("demo", {"name": "demo", "title": "Demo", "icon": "home", "color": "blue"})
        errors = self.validate(folder)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"color"', errors[0])
        self.assertIn("allowed:", errors[0])
        self.assertIn("#RRGGBB", errors[0])

    def test_wrong_name_is_refused(self):
        folder = self.make_app("demo", {"name": "other", "title": "Demo", "icon": "home"})
        errors = self.validate(folder)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"name"', errors[0])
        self.assertIn("allowed: 'demo'", errors[0])

    def test_two_dot_needs_is_refused(self):
        good = self.make_app(
            "good",
            {
                "name": "good",
                "title": "Good",
                "icon": "home",
                "needs": ["svgio", "svgio.Buffer", "os.dupterm|webserial|codeop.compile_command"],
            },
        )
        self.assertEqual(self.validate(good), [])

        bad = self.make_app("demo", {"name": "demo", "title": "Demo", "icon": "home", "needs": ["a.b.c"]})
        errors = self.validate(bad)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"needs"[0]', errors[0])
        self.assertIn("allowed:", errors[0])

    def test_bad_bar_is_refused(self):
        folder = self.make_app("demo", {"name": "demo", "title": "Demo", "icon": "home", "bar": "top"})
        errors = self.validate(folder)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"bar"', errors[0])
        self.assertIn('"shell", "own", "none"', errors[0])

    def test_missing_or_unknown_icon_is_refused(self):
        no_tile = self.make_app("hidden", {"name": "hidden", "title": "Hidden", "tile": False})
        self.assertEqual(self.validate(no_tile), [])

        missing = self.make_app("demo", {"name": "demo", "title": "Demo"})
        errors = self.validate(missing)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/app.json", errors[0])
        self.assertIn('"icon"', errors[0])
        self.assertIn("allowed:", errors[0])

        unknown = self.make_app(
            "unknown",
            {"name": "unknown", "title": "Unknown", "icon": "not_a_material_icon"},
        )
        errors = self.validate(unknown, icons=frozenset({"home", "info"}))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("unknown/app.json", errors[0])
        self.assertIn('"icon"', errors[0])
        self.assertIn("icons.names()", errors[0])

    def test_a_missing_key_is_explained_by_its_own_description(self):
        folder = self.make_app("demo", {"name": "demo", "tile": False})
        errors = self.validate(folder)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn('"title": missing required key (allowed: Display name', errors[0])

    def test_missing_script_file_and_missing_init_are_refused(self):
        bad_script = self.make_app(
            "game",
            {"name": "game", "title": "Game", "icon": "home", "script": "runner"},
            init=False,
        )
        errors = self.validate(bad_script)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("game/app.json", errors[0])
        self.assertIn('"script"', errors[0])
        self.assertIn("runner.py", errors[0])
        self.assertIn("allowed:", errors[0])

        good_script = self.make_app(
            "okgame",
            {"name": "okgame", "title": "OK Game", "icon": "home", "script": "runner"},
            init=False,
            files=("runner.py",),
        )
        self.assertEqual(self.validate(good_script), [])

        no_init = self.make_app("plain", {"name": "plain", "title": "Plain", "icon": "home"}, init=False)
        errors = self.validate(no_init)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("plain/app.json", errors[0])
        self.assertIn('"__init__.py"', errors[0])
        self.assertIn("allowed:", errors[0])

    def test_all_errors_are_reported_at_once(self):
        folder = self.make_app(
            "demo",
            {
                "name": "wrong",
                "title": "Demo",
                "icon": "not_an_icon",
                "color": "123456",
                "bar": "floating",
                "needs": ["x.y.z"],
                "extra": True,
            },
            init=False,
        )
        errors = self.validate(folder, icons=frozenset({"home"}))
        self.assertEqual(len(errors), 7, errors)

    def test_check_fails_on_planted_mistakes_in_apps_and_programs(self):
        os.makedirs(os.path.join(self.top, "apps"), exist_ok=True)
        shutil.copy2(app_packages.APP_SCHEMA_PATH, os.path.join(self.top, "apps", "app.schema.json"))
        os.makedirs(os.path.join(self.top, "apps", "alpha"))
        with open(os.path.join(self.top, "apps", "alpha", "app.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "alpha", "title": "Alpha", "icon": "home", "unknown_flag": True}, f)
        with open(os.path.join(self.top, "apps", "alpha", "__init__.py"), "w", encoding="utf-8") as f:
            f.write("")
        os.makedirs(os.path.join(self.top, "programs", "beta"))
        with open(os.path.join(self.top, "programs", "beta", "app.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "beta", "title": "Beta", "icon": "home", "color": "not-hex"}, f)
        with open(os.path.join(self.top, "programs", "beta", "__init__.py"), "w", encoding="utf-8") as f:
            f.write("")
        with mock.patch.object(app_packages, "ROOT", self.top):
            with self.assertRaises(SystemExit) as cm:
                app_packages.main(["--check"])
        message = str(cm.exception)
        self.assertIn('apps/alpha/app.json: "unknown_flag"', message)
        self.assertIn('programs/beta/app.json: "color"', message)


class ChatclientDependencies(unittest.TestCase):
    def test_chatclient_installs_the_package_that_owns_netsockets(self):
        expected = ["omnipython"]
        self.assertEqual(app_packages.library_package("chatclient")["deps"], expected)
        with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["libraries"]["chatclient"]["deps"], expected)


if __name__ == "__main__":
    unittest.main()
