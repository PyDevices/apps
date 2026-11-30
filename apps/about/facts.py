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

#: ``sys.platform`` of a computer: there the library folders are the computer's own, not a board's.
DESKTOP = ("linux", "darwin", "win32", "cygwin", "emscripten")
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
    for name in ("omnipython", "omnipython-desktop", "omnipython-lvgl"):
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


def _packages_dirs(dirs):
    out = []
    for root in dirs:
        try:
            for name in os.listdir(root):
                out.append((root, name))
        except OSError:
            pass
    return out


def _is_file(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _version_of(module):
    v = getattr(module, "__version__", None)
    return v if isinstance(v, str) else None


def _board_packages():
    """``{name: version}`` for what a board has: omip's record first, then every
    module already loaded that says a version, and each package folder on the
    library path, which is imported (and forgotten again) to read it."""
    found = recorded_versions()
    for name, module in list(sys.modules.items()):
        if "." not in name and not name.startswith("_") and name not in found:
            v = _version_of(module)
            if v:
                found[name] = v
    # Packages (folders with an __init__) on the filesystem: single files there
    # are board configs and drivers, and importing one can switch hardware on.
    for root, name in _packages_dirs(_lib_dirs()):
        if name in found or name in sys.modules or name.startswith((".", "_")):
            continue
        if not (_is_file("%s/%s/__init__.py" % (root, name)) or _is_file("%s/%s/__init__.mpy" % (root, name))):
            continue
        before = set(sys.modules)
        try:
            v = _version_of(__import__(name))
        except Exception:  # an import that fails (or runs out of heap) is just not listed
            v = None
        for key in set(sys.modules) - before:
            del sys.modules[key]
        gc.collect()
        if v:
            found[name] = v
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


def memory_rows():
    rows = (("Memory", _mem()), ("Storage", _disk()))
    return [r for r in rows if r[1]]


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


def _board_notices():
    """A licence or credits file each installed package folder carries: ``[(package, text)]``."""
    out = []
    if not on_board():
        return out
    for root, name in _packages_dirs(_lib_dirs() + _app_dirs()):
        for fname in NOTICE_FILES:
            text = _read("%s/%s/%s" % (root, name, fname))
            if text:
                out.append((name, _clip(text)))
                break
    return sorted(out)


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
    return _board_notices()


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
