# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Write each app's package.json, so one line installs an app on a board.

    python tools/app_packages.py           # write every package.json
    python tools/app_packages.py --check   # fail if one is out of date
    python tools/app_packages.py --check --omnipython ../omnipython
                                           # and if omnipython-desktop leaves out a package the apps need

On the board, ``omip.install("github:PyDevices/apps/apps/<name>")`` then puts
the app's files in ``/apps/<name>``, where Home finds them, and what it imports
from the OmniPython index, micropython-lib or another repository in ``/lib``.

An app that imports from another app (``from ..perch import stage``) installs
that app as well.

A file an app needs that isn't kept here, such as Backline's drum bank, goes in
its app.json as ``"downloads": {"<path in the app>": "<https URL>"}``, and omip
fetches it from there with the rest. Its package.json gives the file's sha256
under ``url_hashes``, so omip leaves a copy that matches alone on the next
install. The sha256 is read from the package.json already there while the URL
is the same, and downloaded once when the URL is new.

Every app needs ``apps/apps-init.json``, which installs the apps folder's
``__init__.py``, so the folder is a package wherever an app is installed from.

Two more files install every app at once: ``apps/package.json``, the bundle,
so ``omip.install("github:PyDevices/apps/apps")`` puts every app from the main
branch in ``/apps``, and ``apps/pyproject.toml``, which a release publishes to
PyPI as ``omnipython-apps`` at the repository's VERSION, so
``pip install omnipython-apps`` installs every app as the package ``apps``,
with ``omnipython-applibs`` at the floor in ``dependency-floors.json`` or newer.
Run this script again after changing VERSION or a floor. An app too big for
most boards, such as Eye Camera,
says ``"bundle": false`` in its app.json: the bundle leaves it out, so a board
installs it by name. omnipython-apps carries every app, since a computer has
the room.

A board with less than 16 MB of flash installs ``apps/apps-small.json`` in
place of the bundle (``omip.install("apps-small")``). It holds every app whose
folder is under 100 KB, and Chess, all listed in ``SMALL`` below. It has to
fit the 496-block filesystem of an 8 MB ESP32 board. The list doesn't change
by itself: when an app crosses the line, the tests say so, and ``SMALL`` is
edited to follow.

The OmniPython index publishes each release's apps as ``app-<name>`` and
``apps``, with the libraries they use at that release's version. A GitHub
install takes the compiled ``applibs`` bundle at the configured floor
or a newer one.

What an app needs is read from its imports, and from the imports of this
repository's libraries it uses. Every name an app imports has to be known
below: from an index, from the firmware or the board config, or one of the
app's own modules. A new name stops the script until it's added to a table.
"""

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = os.path.join(ROOT, "apps")
PROGRAMS = os.path.join(ROOT, "programs")
LIB = os.path.join(ROOT, "lib")
APP_SCHEMA_PATH = os.path.join(APPS, "app.schema.json")
FLOOR_SOURCE = "dependency-floors.json"
APPLIBS_DIST = "omnipython-applibs"
FLOOR_VERSION = re.compile(r"([0-9]+(?:\.[0-9]+)*)(?:(?:a|b|rc)[0-9]+)?(?:\.dev[0-9]+)?")

with open(os.path.join(ROOT, FLOOR_SOURCE), encoding="utf-8") as _f:
    _floor_config = json.load(_f)
FLOORS = _floor_config["floors"]
CI_CEILINGS = _floor_config["ci-ceilings"]


def release_parts(version):
    """Compare the release portion of a floor to an exclusive CI ceiling."""
    match = FLOOR_VERSION.fullmatch(version) if isinstance(version, str) else None
    if match is None:
        raise SystemExit("expected a version such as 0.3.0 or 0.3.0rc1, got %r" % version)
    parts = [int(part) for part in match[1].split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def validate_floors(floors):
    for version in floors.values():
        release_parts(version)
    for name, ceiling in CI_CEILINGS.items():
        # pip's exclusive upper bound also excludes prereleases of the ceiling.
        if release_parts(floors[name]) >= release_parts(ceiling):
            raise SystemExit("%s floor %s must be below its CI ceiling %s" % (name, floors[name], ceiling))

#: Folders in lib/ that hold libraries instead of being one: a namespace
#: package with no __init__.py, whose subpackages each install on their own,
#: so a board takes only the ones its apps use. ``applibs.ui`` is
#: lib/applibs/ui. MicroPython finds a namespace package only in one folder of
#: its path, so a board keeps every one of them in /lib, none frozen.
NAMESPACES = ("applibs",)


def lib_folder(name):
    """The folder of this repository's library *name*: lib/touchkit, or
    lib/applibs/ui for ``applibs.ui``."""
    return os.path.join(LIB, *name.split("."))


def _libraries():
    names = []
    for name in os.listdir(LIB):
        if name in NAMESPACES and os.path.isdir(os.path.join(LIB, name)):
            if os.path.isfile(os.path.join(LIB, name, "__init__.py")):
                # Two packages would each install it, and removing one would take it from the other.
                raise SystemExit("lib/%s is a namespace package: give it no __init__.py" % name)
            names.extend(
                name + "." + sub for sub in os.listdir(os.path.join(LIB, name)) if os.path.isfile(os.path.join(LIB, name, sub, "__init__.py"))
            )
        elif os.path.isfile(os.path.join(LIB, name, "__init__.py")):
            names.append(name)
    return sorted(names)


#: This repository's libraries: every folder in lib/ with an __init__.py, and
#: every subpackage of a `NAMESPACES` folder. The index publishes each as a
#: package of its own, and all of them as one package, applibs.
LIBS = _libraries()
APPLIBS = "applibs"

#: Indexed families that are all part of the `omnipython` wheel on PyPI.
CORE_FAMILIES = (
    "appdev", "audiodev", "boarddev", "displaydev", "hmilink", "medialink",
    "multimer", "wifi_manager",
)

#: Import name -> package on the OmniPython index, besides this repository's libraries.
INDEX = {
    **{name: name for name in CORE_FAMILIES},
    **dict.fromkeys(
        (
            "avmp4mux", "backends", "boardssdp", "httpserver", "inputevents",
            "keycodes", "netsockets", "omnipython", "orientation",
        ),
        "omnipython",
    ),
    "audioeffects": "audioeffects",
    "audioinstruments": "audioinstruments",
    "bledev": "bledev",
    "endpointkit": "endpointkit",
    "icons": "icons",
    "midiports": "midiports",
    "palettes": "palettes",
    "pygraphics": "pygraphics",
    "vtterm": "vtterm",
}

#: This repository's library -> index packages it imports only where they're
#: installed, which an app that uses the library doesn't install for it.
#: applibs.app's connections lists a computer's MIDI ports where midiports is
#: there, it casts and finds receivers through castdisplay where that is, and
#: its Wi-Fi reads Clock's zone from applibs.time where that is. applibs.media's
#: synth plays through soundmodule where that is, and its cast menu and MIDI
#: screen use castdisplay and midiports the same way. castdisplay draws into
#: pygraphics only on CPython, where the firmware's framebuf isn't. applibs.ui's
#: instrument and effect panels wrap an instrument or create an effect only for
#: an app that has the instruments or effects already. It draws with
#: LVGL's own symbols when icons is unavailable.
WHERE_INSTALLED = {
    "applibs.app": {"castdisplay", "applibs.time", "midiports", "soundmodule"},
    "applibs.media": {"castdisplay", "midiports", "soundmodule"},
    "applibs.ui": {"audioeffects", "audioinstruments", "icons"},
    "castdisplay": {"pygraphics"},
}

#: This repository's library -> index packages it imports only inside the
#: functions that make sound. Its own package leaves them out, so the libraries
#: install without the instruments; an app that uses the library gets them.
SOUND = {
    "soundmodule": {"audioeffects", "audioinstruments"},
}

#: Import name -> package on micropython-lib. omip skips it where the firmware
#: has it frozen in, and on CircuitPython.
UPSTREAM = {
    "requests": "requests",
}

#: A module of omnipython -> the micropython-lib package it runs over, which
#: omnipython leaves to the firmware: usb_hid is CircuitPython's usb_hid over
#: usb-device-hid. omip skips it where the firmware has it frozen in, and on
#: CircuitPython, whose usb_hid is built in.
BOARD_UPSTREAM = {
    "usb_hid": "usb-device-hid",
}

#: A library here -> what it needs over HTTP (see applibs.app.net): requests from
#: micropython-lib on MicroPython, and on CircuitPython adafruit_requests from
#: Adafruit's library bundle, since CircuitPython's core has no HTTP client.
#: omip skips the first where the firmware has it frozen in, and reads the
#: second only on CircuitPython.
HTTP = {
    "applibs.time": (("requests",), ("adafruit_requests",)),
    "sayso": (("requests",), ("adafruit_requests",)),
}

#: Board configuration and board-provided APIs. CircuitPython has `wifi`
#: and `usb_hid` built in. BOARD_UPSTREAM supplies the MicroPython USB shim.
BOARD = {"board_config", "board_peripherals", "usb_hid", "wifi"}

#: omnipython's modules for a computer, which omnipython-desktop brings: an app
#: imports one only where it runs on CPython, and a board never needs it.
#: hostcamera opens a computer's camera through ffmpeg, _sdl2 reads its
#: gamepads through SDL2, and Pillow decodes pictures.
COMPUTER = {"PIL", "hostcamera", "_sdl2", "webbrowser"}

#: A module only CPython on a computer has, that pip installs as an extra of
#: omnipython-apps instead of with it: module -> (extra, pip requirement).
#: An app that imports one says so on the screen when it's missing, with
#: the pip line.
# Camera installs its ONNX runtime through the existing detect extra.
EXTRAS = {"onnxruntime": ("detect", "onnxruntime"), "tflite": ("wake", "ai-edge-litert")}

#: The interpreter's own modules and the firmware's C modules. An app that
#: imports an optional one says so on the screen when it's missing.
FIRMWARE = {
    "__main__", "_audioif", "_thread", "_usbhost", "array", "asyncio", "audioairwindows", "audioanalysis", "audiobusio", "audiocore",
    "audiomixer", "audiomp3", "audiospace", "audiospeed", "audiotone", "audioutility", "audiovoices", "audiovorbis", "bluetooth", "btclassic", "cameraio", "castio", "earful",
    "errno", "esp32", "espdl", "firmware_info", "framebuf", "gc", "h264enc", "hashlib", "image", "importlib", "jpegio", "js", "json", "lvgl", "machine",
    "math", "mdns", "micropython", "microcontroller", "network", "numpy", "offheap", "omip", "os", "pixelops", "platform", "random",
    "scipy", "select", "socket", "ssl", "struct", "supervisor", "svgio", "synthio", "sys", "tflite", "threading", "time", "uasyncio", "uctypes", "ulab",
    "usb", "usb_midi", "usbdev",
    # CPython's own, for Terminal's prompt and the Shell's commands there.
    "code", "ctypes", "rlcompleter", "shutil", "traceback",
}

#: What isn't installed from an app's folder.
#: Folders an app keeps beside its code that a board has no use for.
SKIP_DIRS = {"tests", "docs", "tools", "studies", "__pycache__"}
#: Home's main.py goes to the board's root, with a line of its own. A licence
#: an app's folder carries for its artwork stays with the source.
LICENCES = {"LICENSE-APACHE", "NOTICE"}
SKIP_FILES = {"package.json", "AGENTS.md", "README.md", "main.py"} | LICENCES


def app_files(folder):
    """The files an app's folder installs, as paths inside it, sorted."""
    out = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in files:
            if name in SKIP_FILES or name.endswith((".md", ".pyc")):
                continue
            out.append(os.path.relpath(os.path.join(here, name), folder).replace(os.sep, "/"))
    return sorted(out)


_IMPORT_SCANS = {}


def _scan_imports(path: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    # Apps share libraries, so reuse each file's import scan across apps and manifests.
    stat = os.stat(path)
    key = (os.path.realpath(path), stat.st_mtime_ns, stat.st_size)
    cached = _IMPORT_SCANS.get(key)
    if cached is not None:
        return cached

    def top(name: str) -> str:
        parts = name.split(".")
        return ".".join(parts[:2]) if parts[0] in NAMESPACES and len(parts) > 1 else parts[0]

    names, dotted_names, siblings = set(), set(), set()
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(top(alias.name) for alias in node.names)
            dotted_names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                dotted_names.add(node.module)
                dotted_names.update(f"{node.module}.{alias.name}" for alias in node.names)
                if node.module in NAMESPACES:
                    names.update(f"{node.module}.{alias.name}" for alias in node.names)
                else:
                    names.add(top(node.module))
            elif node.level == 2:
                if node.module:
                    siblings.add(node.module.split(".")[0])
                else:
                    siblings.update(alias.name for alias in node.names)
    result = (frozenset(names), frozenset(dotted_names), frozenset(siblings))
    _IMPORT_SCANS[key] = result
    return result


def imported(paths, dotted=False):
    """The top-level names the Python files in *paths* import, leaving out
    relative imports. A name in `NAMESPACES` counts with its subpackage:
    ``from applibs.ui import busy`` and ``from applibs import ui`` both give
    ``applibs.ui``. With *dotted*, every module named in full as well:
    ``from a import b`` gives ``a`` and ``a.b``."""
    names = set()
    for path in paths:
        top_names, dotted_names, _ = _scan_imports(path)
        names.update(dotted_names if dotted else top_names)
    return names


def sibling_apps(paths):
    """The other apps the Python files in *paths* import from, as ``from ..perch import stage`` does."""
    names = set()
    for path in paths:
        _, _, siblings = _scan_imports(path)
        names.update(siblings)
    return names


def python_files(folder):
    out = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and d != "examples"]
        # A main.py is the board's boot line, installed on its own: what an
        # app needs is read from the app.
        out.extend(os.path.join(here, name) for name in files if name.endswith(".py") and name != "main.py")
    return sorted(out)


def lib_needs(name, seen):
    """Add to *seen* what this repository's library *name* imports: index
    packages, and libraries here (by their own names), and theirs."""
    if name not in LIBS:
        return
    for other in imported(python_files(lib_folder(name))):
        if other in WHERE_INSTALLED.get(name, ()):
            continue
        if other in LIBS and other not in seen:
            seen.add(other)
            lib_needs(other, seen)
        elif other in INDEX and INDEX[other] not in seen:
            seen.add(INDEX[other])


IN_DESKTOP = ("endpointkit", "icons", "midiports", "vtterm")


def use_floors(floors):
    """Apply a set of floors while rendering wheel and index requirements."""
    global FLOORS, MINIMUMS, APPLIBS_FLOOR
    validate_floors(floors)
    FLOORS = floors
    APPLIBS_FLOOR = floors[APPLIBS_DIST]
    MINIMUMS = {package: floors[dist] for package, dist in PIP.items() if dist in floors}


def pip_floor(dist):
    return dist + ">=" + FLOORS[dist] if dist in FLOORS else dist


def wheel_requirement(dist):
    requirement = pip_floor(dist)
    if dist in (OMNIPYTHON, DESKTOP):
        requirement += ",<" + CI_CEILINGS[dist]
    return requirement


def library_package(name):
    """What the index's package for this repository's library *name* needs:
    ``{"deps": [...], "upstream": [...], "circuitpython": [...]}``, each a
    sorted list of package names, and ``"minimums": {dep: version}`` for a dep
    `MINIMUMS` names. Its deps are the libraries here and the index packages
    it imports, not what those need in turn."""
    deps, upstream = set(), set(HTTP.get(name, ((), ()))[0])
    for other in imported(python_files(lib_folder(name))):
        if other == name or other in WHERE_INSTALLED.get(name, ()) or other in SOUND.get(name, ()):
            continue
        if other in LIBS:
            deps.add(other)
        elif other in INDEX:
            deps.add(INDEX[other])
        elif other in UPSTREAM:
            upstream.add(UPSTREAM[other])
        elif other in BOARD_UPSTREAM:
            upstream.add(BOARD_UPSTREAM[other])
    body = {
        "deps": sorted(deps),
        "upstream": sorted(upstream),
        "circuitpython": sorted(HTTP.get(name, ((), ()))[1]),
    }
    minimums = {dep: MINIMUMS[dep] for dep in sorted(deps) if dep in MINIMUMS}
    if minimums:
        body["minimums"] = minimums
    return body


def render_libraries():
    """The text of ``lib/applibs.json``: what each library here needs, for the
    index, which publishes each one as a package of its own."""
    body = {
        "libraries": {name: library_package(name) for name in LIBS},
        "generated": "by tools/app_packages.py from lib/; edit the libraries, not this",
    }
    return json.dumps(body, indent=2) + "\n"


def needs(folder):
    """``(deps, upstream, circuitpython)`` for the app in *folder*, as package.json lists them."""
    deps, upstream, circuitpython, _ = needs_and_libraries(folder)
    return deps, upstream, circuitpython


def needs_and_libraries(folder):
    """`needs`, and the libraries here that the app uses, theirs included, sorted."""
    local = {path.split("/")[0].rpartition(".py")[0] or path.split("/")[0] for path in app_files(folder)}
    index, upstream, unknown = set(), set(), set()
    for module in imported(python_files(folder)):
        if module in BOARD_UPSTREAM:
            upstream.add(BOARD_UPSTREAM[module])
        if module in local or module in BOARD or module in FIRMWARE or module in COMPUTER or module in EXTRAS:
            continue
        if module == "apps":
            continue  # another app, which Home brings up on its own
        if module in LIBS:
            index.add(module)
        elif module in INDEX:
            index.add(INDEX[module])
        elif module in UPSTREAM:
            upstream.add(UPSTREAM[module])
        else:
            unknown.add(module)
    if unknown:
        raise SystemExit(
            "%s imports %s, which tools/app_packages.py doesn't know: add each to INDEX, "
            "UPSTREAM, BOARD, COMPUTER or FIRMWARE" % (os.path.relpath(folder, ROOT), ", ".join(sorted(unknown)))
        )
    closure = set()
    for package in sorted(index):
        closure.add(package)
    for package in sorted(index):
        lib_needs(package, closure)
    libraries = sorted(package for package in closure if package in LIBS)
    deps = [[package, ">=" + MINIMUMS[package]] for package in sorted(closure - set(libraries))]
    if libraries:
        deps.insert(0, [APPLIBS, ">=" + APPLIBS_FLOOR])
    # The apps folder's own __init__.py comes with every app, so nothing has
    # to write it on the board: CircuitPython can't while its drive is mounted.
    deps.append([APPS_INIT_URL, "main"])
    # an app that draws with another's modules installs that app too
    top = [os.path.join(folder, name) for name in os.listdir(folder) if name.endswith(".py")]
    for other in sorted(sibling_apps(top)):
        if not os.path.isfile(os.path.join(APPS, other, "app.json")):
            raise SystemExit("%s imports from ..%s, which isn't an app here" % (os.path.relpath(folder, ROOT), other))
        deps.append(["github:PyDevices/apps/apps/" + other, "main"])
    for package in closure:
        upstream.update(HTTP.get(package, ((), ()))[0])
    bundle = sorted({name for package in closure for name in HTTP.get(package, ((), ()))[1]})
    return deps, [[package, "latest"] for package in sorted(upstream)], [[name, "latest"] for name in bundle], libraries


def url_sha256(url):
    """The sha256 of the file at *url*."""
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError as exc:
        raise SystemExit("can't read %s to hash it: %s" % (url, exc))
    return digest.hexdigest()


def download_hashes(folder, downloads):
    """``[path, sha256]`` for each of the app's downloads, as ``url_hashes`` gives them.

    A URL the app's package.json already has keeps the sha256 written beside
    it, so only a new or changed URL is downloaded.
    """
    known = {}
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            old = json.load(f)
        urls = dict(old.get("urls", ()))
        known = {urls.get(path): sha for path, sha in old.get("url_hashes", ())}
    except (OSError, ValueError):
        pass
    return [[path, known.get(url) or url_sha256(url)] for path, url in downloads]


def render(folder):
    """The text of the package.json for the app in *folder*."""
    name = os.path.basename(folder)
    with open(os.path.join(folder, "app.json"), encoding="utf-8") as f:
        info = json.load(f)
    deps, upstream, circuitpython, libraries = needs_and_libraries(folder)
    downloads = sorted(info.get("downloads", {}).items())
    body = {
        "description": "%s, an app for Home" % info.get("title", name),
        "target": "apps/" + name,
        "urls": [[path, path] for path in app_files(folder)] + downloads,
    }
    # omip leaves a downloaded file alone when its copy matches; mip ignores this key.
    if downloads:
        body["url_hashes"] = download_hashes(folder, downloads)
    body["deps"] = deps
    if libraries:
        body[APPLIBS] = libraries
    if upstream:
        body["upstream"] = upstream
    if circuitpython:
        body["circuitpython"] = circuitpython
    body["generated"] = "by tools/app_packages.py from the app's folder; edit the app, not this"
    return json.dumps(body, indent=2) + "\n"


#: The repository's version, which omnipython-apps and omnipython-applibs share.
with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as _f:
    VERSION = _f.read().strip()

LVGL = "omnipython-lvgl"
DESKTOP = "omnipython-desktop"
AUDIODSP = "omnipython-audiodsp"
OMNIPYTHON = "omnipython"

#: What pip installs for each package an app needs on a board (its package.json
#: deps and upstream), so ``pip install omnipython-apps`` brings everything the
#: board install does.
PIP = {
    APPLIBS: APPLIBS_DIST,
    **{name: "omnipython-" + name
       for name in ("audioeffects", "audioinstruments", "palettes", "pygraphics")},
    **dict.fromkeys(("bledev", "omnipython", *CORE_FAMILIES), OMNIPYTHON),
    "requests": "requests",
    **dict.fromkeys(IN_DESKTOP, DESKTOP),
}
use_floors(FLOORS)

#: A module a board's firmware has built in that pip installs on a computer:
#: ulab's numpy and scipy are the real ones there.
FIRMWARE_PIP = {
    "numpy": "numpy",
    "scipy": "scipy",
}

#: A package an app needs on a board that pip has no use for, and why.
NOT_FOR_PIP = {
    # usb_hid's upstream, from micropython-lib; a computer has no USB device stack.
    "usb-device-hid": "makes the board a USB keyboard or gamepad, through MicroPython's machine.USBDevice",
}


def check_desktop_split(omnipython):
    """The names in `IN_DESKTOP` that the omnipython checkout *omnipython*
    doesn't put in omnipython-desktop, read from its mip-split.toml."""
    import tomllib

    with open(os.path.join(omnipython, "mip-split.toml"), "rb") as f:
        split = tomllib.load(f)
    return [name for name in IN_DESKTOP if not split.get(name, {}).get("pypi-desktop")]


#: The package of the apps folder itself: its ``__init__.py``, which makes the
#: folder a package, so applibs.app imports each app in it as ``apps.<app>``. Every
#: app needs it, and the index publishes it as ``apps-init``.
APPS_INIT = "apps-init"
APPS_INIT_URL = "github:PyDevices/apps/apps/%s.json" % APPS_INIT


def render_apps_init():
    """The text of ``apps/apps-init.json``."""
    body = {
        "description": "The apps folder's __init__.py, which every app needs",
        "target": "apps",
        "urls": [["__init__.py", "__init__.py"]],
        "generated": "by tools/app_packages.py from the apps folder; edit the apps, not this",
    }
    return json.dumps(body, indent=2) + "\n"


def render_bundle():
    """The text of ``apps/package.json``: every app but those made for one
    board, each from its own package.json."""
    body = {
        "description": "Every app for Home",
        "target": "apps",
        "urls": [["__init__.py", "__init__.py"]],
        "deps": [["github:PyDevices/apps/apps/" + name, "main"] for name in apps() if in_bundle(name)],
        "generated": "by tools/app_packages.py from the apps folder; edit the apps, not this",
    }
    return json.dumps(body, indent=2) + "\n"


#: The package for a board with less than 16 MB of flash: ``apps/apps-small.json``.
SMALL_PACKAGE = "apps-small"
#: An app whose folder holds less than this, in bytes, goes in apps-small.
SMALL_LIMIT = 100 * 1024
#: Apps in apps-small though their folders are bigger.
SMALL_ANYWAY = ("chess",)
#: The apps in apps-small: every app under SMALL_LIMIT, and SMALL_ANYWAY.
SMALL = (
    "alarms", "battery", "calculator", "camera", "card", "chess", "clock", "files",
    "gamepad", "home", "homeassistant", "info", "lora",
    "link", "mediaplayer", "midicontroller",
    "photos", "roku", "rokucam", "settings", "setup", "showapps", "snake",
    "spectrumanalyzer", "steps", "terminal", "texteditor", "touchcal", "update", "wake",
    "weather",
)


def folder_size(name):
    """The bytes in app *name*'s folder, compiled files left out."""
    total = 0
    for top, folders, files in os.walk(os.path.join(APPS, name)):
        folders[:] = [f for f in folders if f != "__pycache__"]
        total += sum(os.path.getsize(os.path.join(top, f)) for f in files)
    return total


def render_small():
    """The text of ``apps/apps-small.json``: the apps in ``SMALL``, for a
    board with less than 16 MB of flash."""
    unknown = sorted(set(SMALL) - set(apps()))
    if unknown:
        sys.exit("SMALL names %s, which apps/ doesn't hold" % ", ".join(unknown))
    body = {
        "description": "The apps for a board with less than 16 MB of flash",
        "target": "apps",
        "urls": [["__init__.py", "__init__.py"]],
        "deps": [["github:PyDevices/apps/apps/" + name, "main"] for name in sorted(SMALL) if in_bundle(name)],
        "generated": "by tools/app_packages.py from the apps folder; edit the apps, not this",
    }
    return json.dumps(body, indent=2) + "\n"


def pip_layout():
    """``(packages, package_data)`` for pip: each folder of an app that holds
    Python is a package, ``apps.<app>...``, and the app's other files are data
    of the package nearest them. What a board leaves out, pip leaves out too.
    Every app is here, those the bundle leaves out too."""
    packages, data = ["apps"], {"apps": list(LAUNCHER_DATA)}
    for name in apps():
        folder = os.path.join(APPS, name)
        files = app_files(folder)
        dirs = {""}
        for path in files:
            if path.endswith(".py"):
                dirs.add(path.rpartition("/")[0])
        for d in sorted(dirs):
            packages.append("apps." + name + ("." + d.replace("/", ".") if d else ""))
        for path in files:
            if path.endswith(".py"):
                continue
            home = path.rpartition("/")[0]
            while home not in dirs:
                home = home.rpartition("/")[0]
            pkg = "apps." + name + ("." + home.replace("/", ".") if home else "")
            data.setdefault(pkg, []).append(path[len(home) + 1 :] if home else path)
        # A wheel is a copy given away, so it takes the licences for the
        # artwork along, where a board leaves them with the source.
        for notice in sorted(LICENCES):
            if os.path.isfile(os.path.join(folder, notice)):
                data.setdefault("apps." + name, []).append(notice)
    return sorted(packages), data


def pip_requirements():
    """What ``omnipython-apps`` depends on: a pip requirement for each package
    any app needs on a board (see `PIP`), sorted, each once."""
    # Audio processing comes from a separate wheel. The apps import its five
    # modules directly, so they name its floor.
    wanted, unknown = {wheel_requirement(OMNIPYTHON), pip_floor(AUDIODSP)}, set()
    for name in apps():
        deps, upstream, _ = needs(os.path.join(APPS, name))
        for package, _ in deps + upstream:
            if package.startswith("github:PyDevices/apps/") or package in NOT_FOR_PIP:
                continue
            if package in PIP:
                wanted.add(wheel_requirement(PIP[package]))
                if package == APPLIBS:
                    wanted.update((LVGL, wheel_requirement(DESKTOP)))
            else:
                unknown.add(package)
        for module in imported(python_files(os.path.join(APPS, name))):
            if module in FIRMWARE_PIP:
                wanted.add(FIRMWARE_PIP[module])
    if unknown:
        raise SystemExit(
            "the apps need %s, which tools/app_packages.py has no pip requirement for: "
            "add each to PIP, or to NOT_FOR_PIP with the reason" % ", ".join(sorted(unknown))
        )
    # omnipython-desktop is wanted on Pyodide too: applibs.app needs its icons,
    # board_config and midiports there. It marks its own packages that have
    # no build for the browser, so micropip leaves those out instead.
    return sorted(wanted, key=lambda r: (r.startswith("omnipython-applibs"), r))


#: The commands pip installs, each ``module:function``: one opens Home with no
#: terminal window on Windows, the other keeps the terminal (apps/desktop.py).
GUI_SCRIPTS = {"omnipython-apps": "apps.desktop:main"}
CONSOLE_SCRIPTS = {"omnipython-apps-terminal": "apps.desktop:main"}
#: Files of the apps folder itself that pip installs: the Start menu
#: shortcut's icon.
LAUNCHER_DATA = ("omnipython-apps.ico",)

#: omnipython-apps' page on PyPI.
README = """# omnipython-apps

Every app for Home from [PyDevices/apps](https://github.com/PyDevices/apps),
installed as the package `apps`, with the libraries they share
(`omnipython-applibs`) and everything else they need on a
computer:

```bash
pip install --pre omnipython-apps
omnipython-apps
```

`--pre` lets pip take release candidates, and can be left off once the current ones have a final release.

`omnipython-apps` opens Home, and `omnipython-apps chess` one app on its own.
On Windows it opens no terminal window; `omnipython-apps-terminal` keeps one,
for what the apps print. `omnipython-apps --add-shortcut` puts Home in the
Windows Start menu, with its icon.

On a board, `omip.install("apps")` installs the same apps from the OmniPython
index. [The install page](https://github.com/PyDevices/apps/blob/main/docs/get-started/install.md)
says how to start Home once they're in.
"""


def render_pyproject():
    """The text of ``apps/pyproject.toml``."""
    packages, data = pip_layout()
    lines = [
        "# Generated by tools/app_packages.py from the apps folder; edit the apps, not this.",
        "#",
        "# pip install omnipython-apps",
        "",
        "[build-system]",
        'requires = ["setuptools>=77.0.3"]',
        'build-backend = "setuptools.build_meta"',
        "",
        "[project]",
        'name = "omnipython-apps"',
        "# The repository's VERSION: a release publishes it.",
        'version = "%s"' % VERSION,
        'description = "Every app for Home, with everything the apps need"',
        "readme = { text = %s, content-type = \"text/markdown\" }" % json.dumps(README),
        'authors = [{ name = "Brad Barnett" }]',
        'license = "MIT"',
        "# Everything the apps need, as on a board: tools/app_packages.py's PIP table.",
        "dependencies = [",
    ]
    lines += ["    %s," % json.dumps(r) for r in pip_requirements()]
    lines += ["]", "", "# What one app uses when it's there: pip install \"omnipython-apps[detect]\"", "[project.optional-dependencies]"]
    extras = {}
    for name in apps():
        for module in imported(python_files(os.path.join(APPS, name))):
            if module in EXTRAS:
                extras.setdefault(EXTRAS[module][0], set()).add(EXTRAS[module][1])
    lines += ["%s = [%s]" % (extra, ", ".join(json.dumps(r) for r in sorted(reqs))) for extra, reqs in sorted(extras.items())]
    lines += [
        "",
        "[project.urls]",
        'Repository = "https://github.com/PyDevices/apps"',
        'Issues = "https://github.com/PyDevices/apps/issues"',
    ]
    lines += ["", "[project.gui-scripts]"]
    lines += ["%s = %s" % (json.dumps(k), json.dumps(v)) for k, v in sorted(GUI_SCRIPTS.items())]
    lines += ["", "[project.scripts]"]
    lines += ["%s = %s" % (json.dumps(k), json.dumps(v)) for k, v in sorted(CONSOLE_SCRIPTS.items())]
    lines += [
        "",
        "[tool.setuptools]",
        # The explicit package-data list owns which app assets ship.
        'include-package-data = false',
        'package-dir = { "apps" = "." }',
        "packages = [",
    ]
    lines += ["    %s," % json.dumps(p) for p in packages]
    lines += ["]", "", "[tool.setuptools.package-data]"]
    for pkg in sorted(data):
        lines.append("%s = [%s]" % (json.dumps(pkg), ", ".join(json.dumps(f) for f in sorted(data[pkg]))))
    return "\n".join(lines) + "\n"


def apps():
    return sorted(e for e in os.listdir(APPS) if os.path.isfile(os.path.join(APPS, e, "app.json")))


_LOOKUP = object()
_KNOWN_SCHEMA_KEYS = frozenset({
    "$schema", "$id", "title", "description", "default",
    "type", "const", "enum", "minLength", "pattern", "minimum",
    "minItems", "maxItems", "items", "required", "if", "then", "else",
    "propertyNames", "properties", "additionalProperties",
})


def load_app_schema(path=APP_SCHEMA_PATH):
    """Read and return the ``app.json`` JSON Schema dict from *path*."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def icon_names(omnipython=None):
    """The Material icon names from the ``icons`` package, or None when it isn't available.

    Reads ``_material.py`` directly without importing ``icons``, as
    ``applibs.app.index`` does, so neither ``ttfio`` nor FreeType is needed.
    """
    candidates = []
    spec = importlib.util.find_spec("icons")
    if spec is not None and spec.submodule_search_locations:
        candidates.append(os.path.join(list(spec.submodule_search_locations)[0], "_material.py"))
    if omnipython:
        candidates.append(os.path.join(omnipython, "packages", "icons", "icons", "_material.py"))
    if os.environ.get("ICONS_LIB"):
        candidates.append(os.path.join(os.environ["ICONS_LIB"], "icons", "_material.py"))
    if os.environ.get("OMNIPYTHON_LIBRARY"):
        candidates.append(os.path.join(os.environ["OMNIPYTHON_LIBRARY"], "icons", "icons", "_material.py"))
    candidates.append(os.path.join(ROOT, "..", "omnipython", "packages", "icons", "icons", "_material.py"))
    for path in candidates:
        if os.path.isfile(path):
            font_spec = importlib.util.spec_from_file_location("_app_packages_icons", path)
            font = importlib.util.module_from_spec(font_spec)
            font_spec.loader.exec_module(font)
            return frozenset(font.NAMES.decode().split("\n")[:-1])
    return None


def _is_json_type(value, kind):
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    raise ValueError("unsupported schema type %r" % (kind,))


def _where(label, key):
    return "%s: %s" % (label, key) if key else label


def _validate_schema(value, schema, label, key=None, errors=None):
    """Validate *value* against JSON Schema *schema*, appending messages to *errors*."""
    if errors is None:
        errors = []
    unknown_kw = set(schema) - _KNOWN_SCHEMA_KEYS
    if unknown_kw:
        raise ValueError("unsupported keyword(s) in app.schema.json: %s" % ", ".join(sorted(unknown_kw)))
    if "type" in schema and not _is_json_type(value, schema["type"]):
        errors.append(
            "%s: got %s (%r); allowed: %s"
            % (_where(label, key), type(value).__name__, value, schema["type"])
        )
        return errors
    if "const" in schema:
        const = schema["const"]
        if not (type(value) is type(const) and value == const):
            errors.append("%s: got %r; allowed: %s" % (_where(label, key), value, json.dumps(const)))
    if "enum" in schema:
        allowed = schema["enum"]
        if not any(type(value) is type(opt) and value == opt for opt in allowed):
            errors.append(
                "%s: got %r; allowed: %s"
                % (_where(label, key), value, ", ".join(json.dumps(opt) for opt in allowed))
            )
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(
                "%s: got %r; allowed: non-empty string (minLength %d)"
                % (_where(label, key), value, schema["minLength"])
            )
        if "pattern" in schema:
            pat = schema["pattern"]
            if "\n" in value or "\r" in value or not re.search(pat, value):
                desc = schema.get("description", "").rstrip(".")
                allowed = "%s (%s)" % (desc, pat) if desc else "pattern %s" % pat
                errors.append("%s: got %r; allowed: %s" % (_where(label, key), value, allowed))
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: got %r; allowed: integer >= %d" % (_where(label, key), value, schema["minimum"]))
    if isinstance(value, list):
        lo, hi = schema.get("minItems"), schema.get("maxItems")
        if lo is not None and lo == hi and len(value) != lo:
            errors.append("%s: got %d item(s); allowed: %d items" % (_where(label, key), len(value), lo))
        else:
            if lo is not None and len(value) < lo:
                errors.append("%s: got %d item(s); allowed: at least %d" % (_where(label, key), len(value), lo))
            if hi is not None and len(value) > hi:
                errors.append("%s: got %d item(s); allowed: at most %d" % (_where(label, key), len(value), hi))
        if "items" in schema:
            for i, item in enumerate(value):
                _validate_schema(item, schema["items"], label, "%s[%d]" % (key or "root", i), errors)
    if isinstance(value, dict):
        if "required" in schema:
            why = schema.get("description", "").rstrip(".")
            props = schema.get("properties", {})
            for req in schema["required"]:
                if req not in value:
                    req_key = "%s[%s]" % (key, json.dumps(req)) if key else json.dumps(req)
                    hint = props.get(req, {}).get("description", "").rstrip(".") or why
                    note = " (allowed: %s)" % hint if hint else ""
                    errors.append("%s: missing required key%s" % (_where(label, req_key), note))
        if "if" in schema:
            if not _validate_schema(value, schema["if"], label, key, []):
                if "then" in schema:
                    _validate_schema(value, schema["then"], label, key, errors)
            elif "else" in schema:
                _validate_schema(value, schema["else"], label, key, errors)
        if "propertyNames" in schema:
            for k in value:
                prop_key = "%s key %s" % (key, json.dumps(k)) if key else "key %s" % json.dumps(k)
                _validate_schema(k, schema["propertyNames"], label, prop_key, errors)
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for k, v in value.items():
            child_key = "%s[%s]" % (key, json.dumps(k)) if key else json.dumps(k)
            if k in props:
                _validate_schema(v, props[k], label, child_key, errors)
            elif extra is False:
                errors.append("%s: unknown key; allowed: %s" % (_where(label, child_key), ", ".join(sorted(props))))
            elif isinstance(extra, dict):
                _validate_schema(v, extra, label, child_key, errors)
    return errors


def validate_app_json(folder, schema=None, icons=_LOOKUP, root=ROOT):
    """Validate ``<folder>/app.json`` against ``apps/app.schema.json`` and its folder.

    Returns every problem found as a list of messages, each naming the file,
    the key and what is allowed; empty when the manifest is valid.
    """
    if schema is None:
        schema = load_app_schema()
    if icons is _LOOKUP:
        icons = icon_names()
    folder = os.path.normpath(folder)
    path = os.path.join(folder, "app.json")
    abs_root = os.path.abspath(root) if root else ""
    abs_path = os.path.abspath(path)
    if abs_root and abs_path.startswith(abs_root + os.sep):
        label = os.path.relpath(abs_path, abs_root).replace(os.sep, "/")
    else:
        label = path
    try:
        with open(path, encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError) as exc:
        return ["%s: invalid JSON (%s)" % (label, exc)]
    errors = _validate_schema(info, schema, label)
    if not isinstance(info, dict):
        return errors
    folder_name = os.path.basename(folder)
    actual_name = info.get("name")
    if isinstance(actual_name, str) and actual_name != folder_name:
        errors.append('%s: "name": got %r; allowed: %r (must match the folder name)' % (label, actual_name, folder_name))
    icon = info.get("icon")
    if icons is not None and isinstance(icon, str) and icon and icon not in icons:
        errors.append(
            '%s: "icon": %r is not in the icons package; allowed: Material icon names from icons.names()'
            % (label, icon)
        )
    if "script" in info:
        script = info["script"]
        if isinstance(script, str) and script:
            script_file = script + ".py"
            if not os.path.isfile(os.path.join(folder, script_file)):
                errors.append(
                    '%s: "script": %r names %s, which does not exist; allowed: an existing <module>.py file in %s'
                    % (label, script, script_file, folder_name)
                )
    elif not os.path.isfile(os.path.join(folder, "__init__.py")):
        errors.append(
            '%s: "__init__.py": missing in %s; allowed: __init__.py for a module app, or "script" naming an existing <module>.py'
            % (label, folder_name)
        )
    return errors


def validate_all_app_jsons(root=ROOT, omnipython=None):
    """Validate every ``apps/*/app.json`` and ``programs/*/app.json`` under *root*."""
    schema = load_app_schema(os.path.join(root, "apps", "app.schema.json"))
    icons = icon_names(omnipython)
    errors = []
    if icons is None:
        if omnipython:
            errors.append("%s has no packages/icons, so no app's icon can be checked" % omnipython)
        else:
            print("app icons not checked: the icons package isn't installed", file=sys.stderr)
    for sub in ("apps", "programs"):
        top = os.path.join(root, sub)
        if not os.path.isdir(top):
            continue
        for entry in sorted(os.listdir(top)):
            folder = os.path.join(top, entry)
            if os.path.isfile(os.path.join(folder, "app.json")):
                errors.extend(validate_app_json(folder, schema=schema, icons=icons, root=root))
    return errors


def in_bundle(name):
    """Whether app *name* goes in the board bundle: all do but one whose
    app.json says ``"bundle": false``. omnipython-apps takes every app."""
    with open(os.path.join(APPS, name, "app.json"), encoding="utf-8") as f:
        return json.load(f).get("bundle", True)


def generated_block(path, lines):
    """Replace a marked section and keep the surrounding file editable."""
    path = os.path.join(ROOT, path)
    with open(path, encoding="utf-8") as f:
        current = f.read()
    block = re.compile(
        r"^( *# BEGIN generated dependency requirements\n).*?"
        r"(^ *# END generated dependency requirements$)", re.MULTILINE | re.DOTALL
    )
    result, count = block.subn(lambda m: m[1] + "\n".join(lines) + "\n" + m[2], current)
    if count != 1:
        raise SystemExit("%s needs one generated dependency requirements block" % path)
    return path, result


def ci_requirements():
    """Render GitHub Actions environment entries for the test installs."""
    for dist, ceiling in CI_CEILINGS.items():
        name = dist.removeprefix("omnipython-").replace("-", "_").upper()
        yield "%s_REQUIREMENT=%s,<%s" % (name, pip_floor(dist), ceiling)
    for dist in (LVGL, "omnipython-palettes"):
        name = dist.removeprefix("omnipython-").upper()
        yield "%s_CEILING=%s<%s" % (name, dist, CI_CEILINGS[dist])


def dependency_copies():
    """Render the floor used by older scripts and the packaging requirements."""
    yield os.path.join(ROOT, "APPLIBS_FLOOR"), APPLIBS_FLOOR + "\n"
    yield generated_block("pyproject.toml", [
        "dependencies = " + json.dumps([wheel_requirement(OMNIPYTHON)]),
        "",
        "[project.optional-dependencies]",
        "apps = " + json.dumps([wheel_requirement(DESKTOP), LVGL]),
    ])
    ostinato = [
        OMNIPYTHON, DESKTOP, LVGL, "numpy", pip_floor(AUDIODSP),
        pip_floor("omnipython-audioinstruments"), pip_floor("omnipython-audioeffects"),
    ]
    yield os.path.join(PROGRAMS, "ostinato", "requirements-desktop.txt"), (
        "# Generated by tools/app_packages.py from dependency-floors.json.\n"
        + "\n".join(ostinato) + "\n"
    )


def packages():
    """``(path, text)`` for each generated package and dependency file."""
    out = []
    for name in apps():
        out.append((os.path.join(APPS, name, "package.json"), render(os.path.join(APPS, name))))
    out.append((os.path.join(APPS, "package.json"), render_bundle()))
    out.append((os.path.join(APPS, SMALL_PACKAGE + ".json"), render_small()))
    out.append((os.path.join(APPS, APPS_INIT + ".json"), render_apps_init()))
    out.append((os.path.join(LIB, "applibs.json"), render_libraries()))
    out.append((os.path.join(APPS, "pyproject.toml"), render_pyproject()))
    out.extend(dependency_copies())
    return out


def floor_overrides(values, applibs=None):
    updates = {}
    if applibs is not None:
        values = [*values, APPLIBS_DIST + "=" + applibs]
    for item in values:
        name, sep, version = item.partition("=")
        if not sep or name not in FLOORS:
            raise SystemExit("--floor needs a known distribution and version (PACKAGE=VERSION), got %r" % item)
        if name in updates:
            raise SystemExit("floor specified twice for %s" % name)
        updates[name] = version
    return updates


def release_floor_inputs(stream):
    """The floors Prepare release asks for: each input is one JSON line on
    stream, the space-separated floors and then the applibs floor. An input
    GitHub leaves unset arrives as null and asks for nothing."""
    floors = (json.loads(stream.readline()) or "").split()
    legacy = json.loads(stream.readline())
    if legacy:
        floors.append(APPLIBS_DIST + "=" + legacy)
    return floors


def main(argv):
    parser = argparse.ArgumentParser(description="Regenerate Apps package and dependency files.", allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report stale generated files")
    mode.add_argument("--ci-env", action="store_true", help="print requirements for GitHub Actions")
    parser.add_argument("--omnipython", help="check desktop package coverage against this checkout")
    parser.add_argument("--floor", action="append", default=[], metavar="PACKAGE=VERSION",
                        help="change a distribution floor (repeatable)")
    parser.add_argument("--applibs-floor", help="alias for --floor omnipython-applibs=VERSION")
    parser.add_argument("--release-floor-inputs", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if (args.check or args.ci_env) and (args.floor or args.applibs_floor is not None or args.release_floor_inputs):
        parser.error("%s can't be combined with floor overrides" % ("--check" if args.check else "--ci-env"))
    if args.ci_env:
        print("\n".join(ci_requirements()))
        return
    if args.release_floor_inputs:
        args.floor.extend(release_floor_inputs(sys.stdin))
    updates = floor_overrides(args.floor, args.applibs_floor)
    stale = []
    omnipython = args.omnipython
    if omnipython:
        left_out = check_desktop_split(omnipython)
        if left_out:
            sys.exit(
                "the apps need %s from omnipython-desktop, which %s/mip-split.toml doesn't mark "
                "pypi-desktop = true" % (", ".join(left_out), omnipython)
            )
    bad_manifests = validate_all_app_jsons(ROOT, omnipython)
    if bad_manifests:
        sys.exit("\n".join(bad_manifests))
    if updates:
        original = FLOORS
        use_floors(FLOORS | updates)
        try:
            wanted = packages()
            wanted.append((os.path.join(ROOT, FLOOR_SOURCE),
                           json.dumps({"floors": FLOORS, "ci-ceilings": CI_CEILINGS}, indent=2) + "\n"))
        finally:
            use_floors(original)
    else:
        wanted = packages()
    paths = {path for path, _ in wanted}
    for top in (APPS, PROGRAMS):
        for entry in os.listdir(top):
            orphan = os.path.join(top, entry, "package.json")
            if orphan not in paths and os.path.isfile(orphan):
                stale.append(orphan + " (no app for it)")
    for path, text in wanted:
        try:
            with open(path, encoding="utf-8") as f:
                current = f.read()
        except OSError:
            current = None
        if current == text:
            continue
        if args.check:
            stale.append(path)
        elif not stale:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("wrote", os.path.relpath(path, ROOT))
    if stale:
        sys.exit(
            "out of date: %s\nRun python tools/app_packages.py and commit the result."
            % ", ".join(os.path.relpath(p, ROOT) for p in stale)
        )


if __name__ == "__main__":
    main(sys.argv[1:])
