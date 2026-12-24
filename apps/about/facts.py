# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What About shows, read from the running system and left out when a platform can't say.

Nothing here draws. Each function returns plain rows, ``(name, value)``
pairs, so the REPL can print them and a test can check them. A row whose
answer isn't known is not in the list: nothing is guessed, and nothing
is filled in with a dash.
"""

import gc
import os
import sys

try:
    import importlib.metadata as metadata
except ImportError:  # MicroPython and CircuitPython have no package metadata
    metadata = None

#: ``sys.platform`` of a computer or an Android phone: there the library folders are the computer's own, not a board's.
DESKTOP = ("linux", "darwin", "win32", "cygwin", "emscripten", "android")
#: Files a package may carry its licence or credits in.
NOTICE_FILES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "NOTICE", "NOTICE.txt", "COPYING")
#: Longest a licence file's text is shown, in characters: a full licence is pages.
NOTICE_MAX = 1200

_FAMILY = ("github.com/pydevices", "pydevices.com")


def size(n):
    """Bytes as ``"640 KB"``, ``"7.88 MB"`` or ``"1.20 GB"``."""
    if n >= 1000000000:
        return "%.2f GB" % (n / 1e9)
    return "%.2f MB" % (n / 1e6) if n >= 1000000 else "%d KB" % (n // 1024)


def _each_dist():
    return metadata.distributions() if metadata is not None else ()


def _is_ours(dist):
    """Whether a distribution comes from PyDevices: one of its project URLs says so."""
    urls = [dist.metadata.get("Home-page") or ""] + (dist.metadata.get_all("Project-URL") or [])
    return any(f in u.lower() for u in urls for f in _FAMILY)


def _dist_name(dist):
    return dist.metadata["Name"]


def recorded_versions():
    """``{name: version}`` from omip: what the firmware froze in and what omip installed.

    Empty where omip isn't there, or is a copy from before it kept a record.
    A package whose version wasn't known when it was installed is left out.
    """
    try:
        import omip

        found = omip.versions()
    except (ImportError, AttributeError):
        return {}
    return {name: version for name, version in found.items() if version}


def omnipython_version():
    """OmniPython's version, or None when this copy doesn't carry one.

    omip's record says it on a board, whether the firmware froze it in or omip
    installed it. A pip install says it in its metadata. Failing both, a copy
    may have it stamped on its core modules, so ``boarddev`` (which every board
    imports) tells.
    """
    recorded = recorded_versions().get("omnipython")
    if recorded:
        return recorded
    # Not omnipython-lvgl: that wheel carries LVGL's version, not OmniPython's.
    for name in ("omnipython", "omnipython-desktop"):
        if metadata is not None:
            try:
                return metadata.version(name)
            except Exception:
                pass
    try:
        import boarddev

        return getattr(boarddev, "__version__", None)
    except ImportError:
        return None


def on_board():
    """Whether this is a board, where the library folders hold what omip installed."""
    return sys.platform not in DESKTOP


def _is_dir(path):
    try:
        return bool(os.stat(path)[0] & 0x4000)
    except OSError:
        return False


def _lib_dirs():
    """The folders on the path that a board's libraries were installed into: not the firmware's own, not the working folder."""
    if not on_board():
        return []
    return [p for p in sys.path if p not in ("", ".", ".frozen") and p.startswith("/") and _is_dir(p)]


def _app_dirs():
    """The folder this app was installed in, which holds the other apps: omip puts apps wherever the board's Home looks."""
    try:
        here = __file__
    except NameError:
        return []
    base = here.rsplit("/", 2)[0] if "/" in here else ""
    return [base] if base and _is_dir(base) else []


def _subfolders(root):
    """The names of the folders in *root*, from one listing of it."""
    try:
        if hasattr(os, "ilistdir"):
            return [entry[0] for entry in os.ilistdir(root) if entry[1] == 0x4000]
        return [name for name in os.listdir(root) if _is_dir("%s/%s" % (root, name))]
    except OSError:
        return []


def folders():
    """``[(root, name, is_lib)]``: each folder About looks in on a board, sorted by name.

    The package folders on the library path (*is_lib* True), then the apps
    beside this one, each listed once. Empty on a computer. `folder_facts`
    looks in one of them, so a page can show them one at a time.
    """
    if not on_board():
        return []
    out = [(root, name, True) for root in _lib_dirs() for name in _subfolders(root)]
    out += [(root, name, False) for root in _app_dirs() for name in _subfolders(root)]
    return sorted(out, key=lambda f: (not f[2], f[1]))


def _version_of(module):
    v = getattr(module, "__version__", None)
    return v if isinstance(v, str) else None


def known_packages():
    """``{name: version}`` for what a board can say without looking in its folders.

    omip's record of what the firmware froze in and what omip installed, then
    every module already loaded that stamps a version on itself.
    """
    found = recorded_versions()
    for name, module in list(sys.modules.items()):
        if "." not in name and not name.startswith("_") and name not in found:
            v = _version_of(module)
            if v:
                found[name] = v
    return found


def _import_version(name):
    """The version a package stamps on itself, imported and then forgotten again, or None."""
    before = set(sys.modules)
    try:
        v = _version_of(__import__(name))
    except Exception:  # an import that fails (or runs out of heap) is just not listed
        v = None
    for key in set(sys.modules) - before:
        del sys.modules[key]
    gc.collect()
    return v


def folder_facts(root, name, is_lib, known=None):
    """``(version, notice)`` for one of `folders`, from one listing of it.

    *version* is for a package on the library path that *known* (from
    `known_packages`) doesn't have: the folder is imported to read it, since
    only a folder with no record of its own gets this far. Pass no *known* to
    skip that. *notice* is the licence or credits file the folder carries,
    shortened to `NOTICE_MAX`. Either is None when there's none.
    """
    path = "%s/%s" % (root, name)
    try:
        names = os.listdir(path)
    except OSError:
        return None, None
    version = None
    if (
        is_lib
        and known is not None
        and name not in known
        and name not in sys.modules
        and not name.startswith((".", "_"))
        and ("__init__.py" in names or "__init__.mpy" in names)
    ):
        version = _import_version(name)
    notice = None
    for fname in NOTICE_FILES:
        if fname in names:
            text = _read("%s/%s" % (path, fname))
            if text:
                notice = _clip(text)
                break
    return version, notice


def _board_packages():
    """``{name: version}`` for what a board has: `known_packages`, then each
    package folder on the library path that they leave out."""
    found = known_packages()
    for root, name, is_lib in folders():
        if is_lib:
            version, _ = folder_facts(root, name, True, found)
            if version:
                found[name] = version
    return found


def packages():
    """``[(name, version), ...]`` for the PyDevices packages installed here, sorted.

    On a computer these are the pip distributions that name PyDevices as their
    home. On a board they are what omip's record lists, frozen in or installed,
    and the packages that stamp a version on themselves.
    """
    if metadata is not None and sys.implementation.name == "cpython":
        return sorted({(_dist_name(d), d.version) for d in _each_dist() if _is_ours(d)}, key=lambda r: r[0].lower())
    return sorted(_board_packages().items(), key=lambda r: r[0].lower())


def _mem():
    if not hasattr(gc, "mem_free"):
        return None
    free, used = gc.mem_free(), gc.mem_alloc()
    return "%s free of %s" % (size(free), size(free + used))


def _disk():
    # The board's own filesystem: the root, or /flash where the root is only a place to mount others (STM32).
    for path in ("/", "/flash"):
        try:
            st = os.statvfs(path)
        except (AttributeError, OSError):
            continue
        block, total, free = st[1] or st[0], st[2], st[3]
        if total:
            return "%s free of %s" % (size(free * block), size(total * block))
    return None


def memory_rows(storage=True):
    """Free memory, and free storage unless *storage* is False: asking the
    filesystem can take most of a second on a board, as it counts every block."""
    rows = [("Memory", _mem())]
    if storage:
        rows.append(("Storage", _disk()))
    return [r for r in rows if r[1]]


def storage_rows():
    """Free storage on the board's own filesystem, the part of `memory_rows` that can be slow."""
    return [r for r in (("Storage", _disk()),) if r[1]]


def network_rows(ip=None):
    """The Wi-Fi network's name and this board's address. *ip* is the address,
    when the caller already has it."""
    rows = []
    ssid = None
    try:
        import wifi

        info = wifi.radio.ap_info
        ssid = info.ssid if info is not None else None
        if isinstance(ssid, bytes):
            ssid = ssid.decode()
    except Exception:  # no radio, not joined, or a computer
        pass
    if ssid:
        rows.append(("Network", ssid))
    if ip:
        rows.append(("Address", ip))
    return rows


def board_rows(stats, name):
    """The board's name and what it is, from `apps.info.stats` and ``boarddev.name()``."""
    rows = [("Name", name), ("Board", stats.get("board")), ("Chip", chip(stats))]
    return [r for r in rows if r[1]]


def chip(s):
    parts = [p for p in (s.get("cpu"), s.get("mhz") and "%d MHz" % s["mhz"]) if p]
    return ", ".join(parts) or None


def firmware_rows(stats):
    """The interpreter, its build and the day it was made, and OmniPython's version."""
    build = getattr(sys.implementation, "_build", None)
    rows = [("Python", stats.get("python")), ("Build", build), ("Built", stats.get("built")), ("OmniPython", omnipython_version())]
    return [r for r in rows if r[1]]


def _read(path):
    try:
        with open(path) as f:
            return f.read(NOTICE_MAX + 1)
    except (OSError, UnicodeError):
        return None


def _clip(text):
    text = text.strip()
    return text if len(text) <= NOTICE_MAX else text[:NOTICE_MAX].rsplit("\n", 1)[0] + "\n..."


def _dist_notice(dist):
    exp = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
    if not exp or len(exp) > 80 or "\n" in exp:
        classes = [c.rsplit("::", 1)[1].strip() for c in dist.metadata.get_all("Classifier") or [] if c.startswith("License ::")]
        exp = ", ".join(classes)
    return exp


def _installed_closure():
    """The distributions OmniPython's own depend on, found by following their requirements."""
    by_name = {_dist_name(d).lower().replace("_", "-"): d for d in _each_dist()}
    todo = [n for n, d in by_name.items() if _is_ours(d)]
    seen = {}
    while todo:
        name = todo.pop()
        dist = by_name.get(name)
        if dist is None or name in seen:
            continue
        seen[name] = dist
        for req in dist.requires or ():
            if "extra ==" in req:
                continue
            dep = req.split(";")[0]
            for ch in "<>=!~[( ":
                dep = dep.split(ch)[0]
            todo.append(dep.strip().lower().replace("_", "-"))
    return sorted(seen.values(), key=lambda d: _dist_name(d).lower())


def installed_licences():
    """``[(name, licence)]`` for each PyDevices package installed on a computer and what it requires,
    as their own metadata says; empty on a board, which has `notices` instead."""
    rows = []
    if metadata is not None and sys.implementation.name == "cpython":
        for d in _installed_closure():
            lic = _dist_notice(d)
            if lic:
                rows.append(("%s %s" % (_dist_name(d), d.version), lic))
    return rows


def notices():
    """``[(package, text)]``: the licence or credits file each package folder on a board carries, if it has one."""
    out = []
    for root, name, is_lib in folders():
        _, text = folder_facts(root, name, is_lib)
        if text:
            out.append((name, text))
    return sorted(out)


def firmware_notices():
    """``[(title, text)]``: the third-party notices the firmware carries for what it was built from.

    Empty on a firmware that carries none, and on a computer.
    """
    try:
        import firmware_info
    except ImportError:
        return []
    return firmware_info.notices()


def reflow(text):
    """Join the lines of each paragraph that was wrapped for a terminal, so the screen wraps it to its own width.

    A paragraph with an indented or bulleted line is a list: it keeps its breaks.
    """
    out = []
    for para in text.split("\n\n"):
        lines = para.split("\n")
        if any(l[:1] in (" ", "-", "\t") for l in lines[1:]) or any(l[:1] in (" ", "-") for l in lines[:1]):
            out.append(para)
        else:
            out.append(" ".join(l.strip() for l in lines))
    return "\n\n".join(out)
