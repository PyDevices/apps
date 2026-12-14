# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Launcher: start switchable apps by name, and switch between them.

::

    # main.py
    from applibs.app.launcher import Launcher, run_pending_script
    run_pending_script()            # first: a plain script a switch asked for

    import board_config
    from appdev import App

    launcher = Launcher(App(board_config), {
        "face": "apps.face",        # name -> module with main(scope)
        "steps": "apps.steps",
    }, home="face")
    launcher.boot()                 # starts "face", or the app a restart asked for

    # later, from a button, a gesture or the REPL:
    launcher.switch("steps")

Each switch closes the old app's `AppScope <applibs.app.scope.AppScope>` (its
timers, subscriptions, devices, LVGL objects and modules) and starts the
new one in the same process. After the close it checks the heap: if free
memory or the largest free block has fallen below its threshold, or the old
app's ``close()`` raised or couldn't release something, it **restarts** the
program straight into the new app instead, so memory can't run out however
the apps behave. How it restarts depends on the host:

==================  ==========================  ===================================
Host                The next app's name         Restart
==================  ==========================  ===================================
ESP32 (MicroPython) ``machine.RTC().memory()``  ``machine.soft_reset()``, or
                                                ``machine.reset()`` from a callback;
                                                main.py calls ``boot()`` again
CircuitPython       a file, ``/data/.next_app`` ``supervisor.reload()``, or
                                                ``microcontroller.reset()`` from a
                                                callback; code.py calls ``boot()``
                                                again
Other boards        a file, ``/data/.next_app`` the same as ESP32
Desktop MicroPython ``<data root>/.next_app``   exit with code 75, which
                                                ``applibs.app.run()`` and
                                                ``python -m applibs.app.launcher``
                                                answer by starting it again
CPython             ``<data root>/.next_app``   ``os.execv`` of the same command
Browser (wasm)      the page URL's ``?app=``    reload the page
==================  ==========================  ===================================

The file is in the data root (see ``applibs.app.data``), so it moves with
``data_root``. ``OMNIPYTHON_NEXT_APP`` overrides its path.

A plain script (`Launcher.add_script`, or ``"script"`` in an
``app.json``) builds its own ``App`` when imported, so it never runs in the
launcher's process: the launcher restarts the program into it, and
`run_pending_script`, first thing in ``main.py``, runs it and restarts
back to the home screen when it quits.

See applibs.app's README.md.
"""

import gc
import sys

import multimer

from . import data, foreground
from .data import DESKTOPS
from .scope import AppScope, _error, mem_free

#: The exit code a desktop MicroPython program uses to ask for a restart.
RESTART_EXIT_CODE = 75

#: The largest block the launcher's baseline measurement looks for, in bytes.
#: On an ESP32 with PSRAM the heap grows on demand, so an uncapped search
#: briefly takes nearly all of the PSRAM; a stale reference to that buffer on
#: the C stack can then keep it alive into the first app, which reads as a
#: heap already half gone.
PROBE_LIMIT = 1 << 20

#: The smallest block the first switch settles for before it restarts instead.
_SETTLE_FLOOR = 4096

MICROPYTHON = sys.implementation.name == "micropython"

#: Whether this host can read its heap, and so checks it after a close.
_HEAP = hasattr(gc, "mem_free")


def _print_exc(exc):
    pe = getattr(sys, "print_exception", None)
    if pe is not None:
        pe(exc)
    else:
        import traceback

        traceback.print_exception(type(exc), exc, exc.__traceback__)


def _say(msg):
    print("applibs.app.launcher: " + msg)


def largest_free_block(limit=None, within=64):
    """The largest bytearray that can be allocated now, in bytes, to
    *within* bytes below it.

    None where the heap can't be read (CPython). It finds the size by
    trying allocations, so it costs a few collections: use it to measure,
    not on every switch. *limit* caps the search. Each halving of *within*
    is one more try, and on an ESP32's PSRAM a try takes a quarter second.
    """
    if not hasattr(gc, "mem_free"):
        return None
    gc.collect()
    if limit is not None and _can_allocate(limit):
        # The usual case on a big heap: one allocation instead of a search,
        # which on an ESP32's PSRAM takes seconds.
        gc.collect()
        return limit
    lo = 0
    hi = gc.mem_free() if limit is None else min(limit, gc.mem_free())
    while hi - lo > within:
        mid = ((lo + hi) // 2) & ~15
        try:
            b = bytearray(mid)
            b = None
            lo = mid
        except MemoryError:
            hi = mid
        gc.collect()
    return lo


def _can_allocate(n):
    try:
        b = bytearray(n)
        b = None
        return True
    except MemoryError:
        return False


def _can_gather(n, piece=PROBE_LIMIT):
    """True when *n* bytes can be allocated now, in pieces of *piece*.

    Where the heap grows on demand (an ESP32's PSRAM), ``gc.mem_free()``
    counts only what the heap holds now, so it can read low while there is
    room to grow; this asks the allocator instead.
    """
    pieces = []
    got = 0
    try:
        while got < n:
            k = min(piece, n - got)
            pieces.append(bytearray(k))
            got += k
        return True
    except MemoryError:
        return False
    finally:
        pieces = None
        gc.collect()


def _import(modname):
    mod = __import__(modname)
    for part in modname.split(".")[1:]:
        mod = getattr(mod, part)
    return mod


def lacks(needs):
    """Return the first of *needs* this interpreter doesn't have, or None.

    Args:
        needs (list): What an app's ``app.json`` lists under ``"needs"``:
            module names (``"audiomp3"``) and attributes of modules
            (``"os.dupterm"``). One of several, any of which will do,
            is written with ``|`` between them (``"os.dupterm|webserial"``).
    """
    for need in needs or ():
        if not any(_has(one) for one in need.split("|")):
            return need
    return None


def too_small(screen, size=None):
    """Why an app made for *screen* can't open on a display of *size*, or None.

    Args:
        screen (list): What an app's ``app.json`` gives as ``"screen"``: the
            smallest screen it is made for, as ``[width, height]`` in pixels.
            None or empty fits any screen.
        size (tuple): The display's ``(width, height)``. None reads the
            default LVGL display, where a program has opened one; with no
            display open, nothing is too small.

    Returns:
        str: What it needs and what this display is, as in ``"a screen of at
        least 800 x 480; this one is 480 x 320"``, or None when it fits.
    """
    if not screen:
        return None
    if size is None:
        size = _display_size()
        if size is None:
            return None
    w, h = size
    if w >= screen[0] and h >= screen[1]:
        return None
    return "a screen of at least %d x %d; this one is %d x %d" % (screen[0], screen[1], w, h)


def _display_size():
    # Only a display the program opened counts: lvgl isn't imported for this
    # on CPython. MicroPython keeps a built-in lvgl out of sys.modules, so
    # there the import only looks it up, and an uninitialized one has none.
    lv = sys.modules.get("lvgl")
    if lv is None and sys.implementation.name != "cpython":
        try:
            import lvgl as lv
        except ImportError:
            return None
    # Not initialised yet, or not any more: a window closed while the
    # program starts takes LVGL down with it.
    if lv is None or not lv.is_initialized():
        return None
    disp = lv.display_get_default()
    if disp is None:
        return None
    return disp.get_horizontal_resolution(), disp.get_vertical_resolution()


def _has(need):
    module, _, name = need.partition(".")
    try:
        found = __import__(module)
    except ImportError:
        return False
    return not name or hasattr(found, name)


#: What applibs.app writes to an apps folder that has no ``__init__.py``.
INIT_TEXT = "# The apps folder is a package: applibs.app imports each app in it as %s.<app>.\n"


def _split_folder(folder):
    """``(parent, package)`` for an apps folder: ``("", "apps")`` for
    ``"apps"``, ``("/sd", "apps")`` for ``"/sd/apps"``."""
    f = folder
    while len(f) > 1 and f[-1] in "/\\":
        f = f[:-1]
    i = max(f.rfind("/"), f.rfind("\\"))
    if i < 0:
        return "", f
    return (f[:i] if i > 0 else f[0]), f[i + 1 :]


def _identifier(name):
    if not name or name[0] in "0123456789":
        return False
    return all(c == "_" or "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9" for c in name)


def _ensure_init(folder, package):
    """Make *folder*'s ``__init__.py`` if it has none, compiled or not. True
    when it made one.

    Where it can't (a read-only filesystem, as CircuitPython's is to code
    while its drive is mounted), it says what to add and carries on: the
    folder still imports as a namespace package on MicroPython, CircuitPython
    and CPython, as long as nothing earlier on the path is a package of the
    same name."""
    import os

    path = folder + "/__init__.py"
    for have in (path, path[:-3] + ".mpy"):
        try:
            os.stat(have)
            return False
        except OSError:
            pass
    try:
        with open(path, "w") as f:
            f.write(INIT_TEXT % (package,))
    except OSError as exc:
        _say(
            "the apps folder %r has no __init__.py and applibs.app couldn't make one (%s): "
            "its apps import as %s.<app> without it, but add an empty %s/__init__.py" % (folder, exc, package, folder)
        )
        return False
    _say("made %s, so the apps in %r import as %s.<app>" % (path, folder, package))
    return True


def _read_folder(folder):
    """``[(entry, app.json contents, entry's folder), ...]`` for each app in
    *folder*, sorted; None when *folder* doesn't exist."""
    import json
    import os

    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return None
    out = []
    for entry in entries:
        where = folder + "/" + entry
        try:
            with open(where + "/app.json") as f:
                info = json.load(f)
        except OSError:
            continue  # not an app
        out.append((entry, info, where))
    return out


def _installed(package):
    """``[(entry, app.json contents, entry's folder), ...]`` for the apps in
    the installed package *package* (CPython), or None when there is none."""
    import importlib.util

    try:
        spec = importlib.util.find_spec(package)
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    out = []
    for where in spec.submodule_search_locations:
        out.extend(_read_folder(where) or ())
    return out or None


# -- where the next app's name is kept, per host ------------------------------


def host():
    """Which restart path this interpreter takes: ``"board"``, ``"desktop"``
    (desktop MicroPython), ``"cpython"``, ``"browser"`` or ``"circuitpython"``."""
    plat = sys.platform
    if plat in ("webassembly", "emscripten"):
        return "browser"
    name = sys.implementation.name
    if name == "cpython":
        return "cpython"
    if plat in DESKTOPS:
        return "desktop"
    if name == "circuitpython":
        return "circuitpython"
    return "board"


#: Apps that took a new name, by the old one. A `Launcher` given an old name
#: with no app of that name opens the app under its new one, so what was
#: saved before the rename still finds it: the app a restart left for the
#: next boot, a browser page's ``?app=``, the hidden apps list (but see
#: ``_FOLDED``), and a ``main.py`` that names it. `Launcher.scan` leaves out an app folder still
#: under its old name when the new one is installed beside it.
RENAMED = {
    "repl": "terminal", "hidden": "showapps", "watch": "clock",
    "security": "camera", "detect": "camera",
    "medialink_walkie_talkie": "link", "medialink_hands_free": "link",
    "medialink_baby_monitor": "link", "medialink_doorbell": "link",
    "medialink_video_doorbell": "link", "medialink_videophone": "link",
    "medialink_surveillance_camera": "link",
}

#: Where a renamed app opens its successor, as its scope's ``at``.
_RENAMED_AT = {
    "security": "Security", "detect": "Detect",
    "medialink_walkie_talkie": "walkie_talkie",
    "medialink_hands_free": "hands_free",
    "medialink_baby_monitor": "baby_monitor",
    "medialink_doorbell": "doorbell",
    "medialink_video_doorbell": "video_doorbell",
    "medialink_videophone": "videophone",
    "medialink_surveillance_camera": "surveillance_camera",
}

#: Old names that are now one part of an app with more in it. Hiding one of
#: these doesn't hide the app that took it in.
_FOLDED = ("watch",) + tuple(_RENAMED_AT)

#: Apps that are no longer part of the set. An install doesn't take an app's
#: folder off a board, so `Launcher.scan` leaves out a folder still there under
#: one of these names, and Home has no tile for it. Shell was Terminal with
#: micropython-lib's upysh loaded: ``from upysh import *`` at Terminal's
#: prompt gives the same commands.
RETIRED = ("shell",)


def current_name(name):
    """The name app *name* goes by now: its new one if it was renamed, else *name*."""
    return RENAMED.get(name, name)


class _AppNames:
    def __init__(self, order):
        self._names = tuple(order)

    def __contains__(self, name):
        return name in self._names or (isinstance(name, str) and current_name(name) in self._names)

    def __iter__(self):
        return iter(self._names)

    def __getitem__(self, index):
        return self._names[index]

    def __len__(self):
        return len(self._names)

    def __eq__(self, other):
        if isinstance(other, _AppNames):
            other = other._names
        return self._names == other

    def __hash__(self):
        return hash(self._names)

    def __repr__(self):
        return repr(self._names)

    def count(self, name):
        return self._names.count(name)

    def index(self, name, *bounds):
        return self._names.index(name, *bounds)


def _state_path():
    path = data._getenv("OMNIPYTHON_NEXT_APP")
    if path:
        return path
    root = data.root()
    data.makedirs(root)
    return data.join(root, ".next_app")


def _hidden_path():
    """Where the hidden list is kept: ``.hidden_apps.json`` in the data root,
    beside the restart file."""
    root = data.root()
    data.makedirs(root)
    return data.join(root, ".hidden_apps.json")


def _load_hidden():
    import json

    try:
        with open(_hidden_path()) as f:
            found = json.load(f)
    except OSError:
        return {}
    except ValueError as exc:
        print("applibs.app: the hidden apps list is unreadable, so none is hidden:", exc)
        return {}
    if not isinstance(found, dict):
        print("applibs.app: the hidden apps list isn't a name-to-reason table, so none is hidden")
        return {}
    return found


def _save_hidden(hidden):
    import json

    with open(_hidden_path(), "w") as f:
        json.dump(hidden, f)


_MAGIC = b"applibs.app:"


def _rtc():
    try:
        import machine

        rtc = machine.RTC()
        if not hasattr(rtc, "memory"):
            return None
        return rtc
    except (ImportError, AttributeError, ValueError, OSError):
        return None


#: How a pending script is told from a pending app: ``script:<module>``.
SCRIPT = "script:"


def save_next(name, count=1, path=None):
    """Keep *name* (and how many restarts in a row led here) for the next boot.

    *path* is a folder the next boot puts on ``sys.path`` first: a script's
    own folder.
    """
    text = "%s\n%d" % (name, count)
    if path:
        text += "\n" + path
    h = host()
    if h == "browser":
        return  # carried by the URL the restart navigates to
    if h == "board":
        rtc = _rtc()
        if rtc is not None:
            rtc.memory(_MAGIC + text.encode())
            return
    with open(_state_path(), "w") as f:
        f.write(text)


def take_next():
    """The ``(name, count)`` a restart left for this boot, cleared once read, or None."""
    rec = read_next(clear=True)
    return None if rec is None else rec[:2]


def read_next(clear=False):
    """The ``(name, count, path)`` a restart left for this boot, or None.

    Cleared once read when *clear*; left for `Launcher.boot` otherwise.
    """
    h = host()
    text = None
    if h == "browser":
        return _browser_take(clear)
    if h == "board":
        rtc = _rtc()
        if rtc is not None:
            raw = bytes(rtc.memory())
            if not raw.startswith(_MAGIC):
                return None
            if clear:
                rtc.memory(b"")
            text = raw[len(_MAGIC) :].decode()
    if text is None:
        import os

        path = _state_path()
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            return None
        if clear:
            try:
                os.remove(path)
            except OSError:
                pass
    parts = text.split("\n")
    if not parts[0]:
        return None
    try:
        count = int(parts[1]) if len(parts) > 1 else 1
    except ValueError:
        count = 1
    return parts[0], count, (parts[2] if len(parts) > 2 and parts[2] else None)


def _browser_params():
    import js

    return js, js.URLSearchParams.new(js.window.location.search)


def _browser_take(clear=True):
    js, params = _browser_params()
    name = params.get("app")
    if not name:
        return None
    try:
        count = int(params.get("app_restarts") or 1)
    except ValueError:
        count = 1
    path = params.get("app_path") or None
    if clear:
        params.delete("app")
        params.delete("app_restarts")
        params.delete("app_path")
        loc = js.window.location
        q = params.toString()
        js.window.history.replaceState(None, "", loc.pathname + ("?" + q if q else "") + loc.hash)
    return str(name), count, (str(path) if path else None)


#: True while a launcher's scheduled start (`Launcher._resume`) runs.
_resuming = False


def _in_callback():
    """True while multimer is delivering timer callbacks, or a launcher's
    scheduled start runs."""
    return _resuming or bool(getattr(multimer._dispatch, "_in_deliver", False))


def restart_into(name, count=1, path=None):
    """Restart the program straight into app *name*, the host's way.

    With *name* None the program restarts with nothing pending, so it starts
    as it does from cold: on its home screen. Doesn't return where the host
    can restart (it exits, execs or resets). In a browser it returns after
    asking for the reload: stop work and let the page go.
    """
    h = host()
    if h == "browser":
        js, params = _browser_params()
        for key in ("app", "app_restarts", "app_path"):
            params.delete(key)
        if name is not None:
            params.set("app", name)
            params.set("app_restarts", str(count))
            if path:
                params.set("app_path", path)
        js.window.location.search = params.toString()
        return
    if name is not None:
        save_next(name, count, path)
    else:
        try:
            read_next(clear=True)
        except Exception:
            pass
    if h == "board":
        import machine

        # soft_reset() raises SystemExit, which only reaches the REPL from
        # top-level code. From a callback (a timer, a button, an LVGL event:
        # how an app asks to switch) the scheduler that ran it catches the
        # exception and the program carries on, so reset the chip instead;
        # RTC memory survives that too.
        if _in_callback():
            machine.reset()
        # A callback multimer didn't deliver (a pin IRQ, say) can't be told
        # apart: if the soft reset is swallowed, this timer resets the chip.
        # A real soft reset stops it with every other timer.
        multimer.after(500, lambda t: machine.reset(), name="launcher.reset")
        machine.soft_reset()
    elif h == "circuitpython":
        import microcontroller
        import supervisor

        # The same as a board's soft reset: reload() raises an exception that
        # a callback's caller catches, so from a callback reset the chip; the
        # file in /data survives either.
        if _in_callback():
            microcontroller.reset()
        multimer.after(500, lambda t: microcontroller.reset(), name="launcher.reset")
        supervisor.reload()
    elif h == "desktop":
        import os

        if not (hasattr(os, "getenv") and os.getenv("OMNIPYTHON_SUPERVISED")):
            sys.stderr.write(
                "applibs.app.launcher: exiting so the program can restart%s; "
                "run it under `python -m applibs.app.launcher <command>` to restart automatically\n"
                % (
                    ""
                    if name is None
                    else " into the script %r" % (name[len(SCRIPT) :],)
                    if name.startswith(SCRIPT)
                    else " into %r" % (name,)
                )
            )
        # The exit code alone doesn't always get out: raised from a timer or
        # an LVGL event (a click on the home screen) it can be caught on the
        # way and the program ends with 0. So tell the supervisor in a file too.
        flag = data._getenv("APPKIT_RESTART_FILE")
        if flag:
            try:
                with open(flag, "w") as f:
                    f.write("restart")
            except OSError:
                pass
        # Or multimer's exit hook keeps the program alive on its timers, or
        # the foreground loop (applibs.app.serve) on its own, and the exit never
        # happens.
        foreground.stop()
        multimer.stop_all()
        multimer.keepalive(False)
        sys.exit(RESTART_EXIT_CODE)
    else:
        import os

        argv = getattr(sys, "orig_argv", None) or [sys.executable] + sys.argv
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except Exception:
                pass
        os.execv(sys.executable, argv)


# -- plain scripts --------------------------------------------------------------


def _app_done(app):
    return app is None or app.quit_requested


def _bring_inputs():
    # A Bluetooth keyboard or mouse chosen in Home types and points in the
    # script too: its App reads them once they're registered here. A USB one
    # it finds itself.
    try:
        from . import connections

        connections.inputs()
    except Exception as exc:  # noqa: BLE001 - the script runs without them
        _say("no Bluetooth keyboards or mice for the script: %s" % (exc,))


def run_pending_script(data_root=None):
    """Run the script a launcher restarted into, if there is one.

    Call it first thing in ``main.py``, before anything opens the display or
    builds an ``App`` (``applibs.app.run()`` does). With nothing pending it
    returns False at once. With a script pending it imports the script,
    waits until the ``App`` the script built has quit (a script may keep
    running on its timers after its body ends), then restarts the program,
    which comes back up on its home screen: it doesn't return. In a browser
    it returns True once the restart is arranged; the caller should then do
    nothing more.

    *data_root* is the program's data root, where a desktop's restart file
    is (see ``applibs.app.data``).
    """
    if data_root is not None:
        data.set_root(data_root)
    try:
        rec = read_next()
    except Exception as exc:
        _say("could not read the pending app: %s" % (exc,))
        return False
    if rec is None or not rec[0].startswith(SCRIPT):
        return False
    read_next(clear=True)
    module = rec[0][len(SCRIPT) :]
    path = rec[2]
    if path and path not in sys.path:
        sys.path.insert(0, path)
    _say("running the script %r" % (module,))
    _bring_inputs()
    app = None
    try:
        _import(module)
        from appdev import App

        app = App.current()
        if not _app_done(app):
            # What the script would have done itself had it called run().
            app.run()
    except SystemExit:
        pass  # the script's own way out
    except Exception as exc:
        _say("the script %r failed" % (module,))
        _print_exc(exc)
    if not _app_done(app):
        # The host runs the loop (a browser page): restart when the script quits.
        app.on_quit(lambda: restart_into(None))
        return True
    app = None
    _say("the script %r has ended; restarting to the home screen" % (module,))
    restart_into(None)
    return True


def _shed_services():
    """Have the services that hold memory between apps (`applibs.app.services`:
    the board's synth, the Bluetooth speaker) give back what they can before
    a restart for a low heap; True when one did."""
    module = sys.modules.get("applibs.app.services")
    if module is None:
        return False
    try:
        return bool(module.shed())
    except Exception as exc:  # noqa: BLE001 - a restart still frees it
        _print_exc(exc)
        return False


def _services_held():
    """Bytes the running services (`applibs.app.services`) hold on purpose: a
    second screen's stream, say. 0 when none runs."""
    module = sys.modules.get("applibs.app.services")
    if module is None:
        return 0
    try:
        return module.held()
    except Exception as exc:  # noqa: BLE001 - judge the heap as it reads
        _print_exc(exc)
        return 0


# -- the launcher ---------------------------------------------------------------



class Launcher:
    """Owns the long-lived App, starts apps by name and switches between them.

    *apps* maps a name to the module holding that app's ``main(scope)``
    (``{"steps": "apps.steps"}``); `add` registers more. *home* is
    started by `boot` when no restart is pending, and after an app
    fails to start.

    *min_free* and *min_block* are the heap thresholds in bytes, checked
    after each close: free heap, and the largest block that can still be
    allocated. Free heap under *min_free* is tried by allocating that much
    in 1 MB pieces, since a heap that grows on demand reads low. Left as
    None they are half the free heap and a quarter of the largest free
    block (looked for up to ``PROBE_LIMIT``, 1 MB), measured when the
    launcher first starts an app. Where the first switch can't have that
    block, it halves it until it can, and takes a quarter of that instead.
    What the running services hold on purpose (`applibs.app.services.held`)
    beyond what they held then moves *min_free* in proportion, as if the
    baseline had been measured beside it: a second screen's stream, started
    after Home, takes megabytes the next app can't have back, and isn't the
    app's leak.
    Hosts that can't read their heap (CPython) skip the check and rely on
    ``close()``'s own report. *max_restarts* bounds restarts in a row, so a
    threshold the program can never meet doesn't restart it forever.
    """

    def __init__(self, app=None, apps=None, *, home=None, shell=None, min_free=None, min_block=None, max_restarts=3):
        if app is None:
            from appdev import App

            app = App.current() or App()
        self.app = app
        self._apps = {}
        self._order = []  # names, in the order they were added
        #: Script entries: name -> (module, folder to put on sys.path or None).
        self._scripts = {}
        for name in apps or ():
            self.add(name, apps[name])
        self.home = home
        #: What's around an app (``applibs.app.Shell``): it gives each scope its
        #: ``root`` before the app's ``main`` runs. None: the app makes its own.
        self.shell = shell
        #: Each scanned app's ``app.json``, by name.
        self.info = {}
        #: The apps `scan` left out, by name, with what each needs that this
        #: device lacks.
        self.left_out = {}
        self._hidden = None  # name -> reason, read from the data root when first asked
        self.min_free = min_free
        self.min_block = min_block
        self.max_restarts = max_restarts
        #: The running app's name and scope, or None.
        self.current = None
        self.scope = None
        #: Restarts in a row that led to this process (0 on a cold start).
        self.restarts = 0
        self._streak = 0
        #: In-process switches done by this process.
        self.switches = 0
        #: What the last close() couldn't release.
        self.problems = []
        #: Free heap and largest free block when the launcher started.
        self.baseline = None
        #: What the services held then, in bytes (`applibs.app.services.held`).
        self.baseline_held = 0
        # The block threshold measured at the start, until the first switch
        # has checked it can be met; see `_settle_block`.
        self._start_block = None
        self._free_measured = False  # min_free came from the baseline, not the caller
        #: How the last switch went: ``(how, ms, free)`` with how one of
        #: ``"start"``, ``"switch"``, ``"restart"``.
        self.last = None
        #: The app a `request` is waiting to switch to, or None.
        self._pending = None
        #: Where that request asks the app to open (its ``at``), or None.
        self._at = None
        # The request timers and their callback are made here, so a request
        # allocates nothing. Made while an app runs, they would land among its
        # objects and, still alive when the heap is checked after its close,
        # split the free space it left. Two, because a request made while one
        # is firing (an app's main() switching on) can't re-arm that one.
        self._request_timers = (
            multimer.Timer(-1, name="launcher.switch"),
            multimer.Timer(-1, name="launcher.switch"),
        )
        self._firing = None
        self._requesting = 0  # calls of `request` under way
        self._on_request_cb = self._on_request
        self._resume_cb = self._resume
        #: ``(t0, reason, free)`` from closing an app for a request whose
        #: heap check and start are still to come; see `_on_request`.
        self._closed = None
        self._restarting = False

    # -- registry -------------------------------------------------------

    def add(self, name, module=None):
        """Register app *name*, whose ``main(scope)`` is in *module* (default *name*)."""
        self._scripts.pop(name, None)
        self._register(name, module or name)

    def _register(self, name, module):
        if name not in self._apps:
            self._order.append(name)
        self._apps[name] = module

    def add_script(self, name, module=None, path=None):
        """Register *name* as a plain script: *module* (default *name*) builds
        its own ``App`` when imported, so it runs in a fresh process.

        Switching to it restarts the program into the script; when the
        script's ``App`` quits, the program restarts to the home screen.
        *path* is a folder to put first on ``sys.path`` before the import.
        """
        self._register(name, module or name)
        self._scripts[name] = (module or name, path)

    def is_script(self, name):
        """True when *name* is a plain script rather than an app."""
        return name in self._scripts

    def module(self, name):
        """The module app *name* is imported as (``"apps.clock"``), or None
        for a name that isn't registered."""
        return self._apps.get(name)

    def scan(self, folder="apps"):
        """Register every app in *folder*, and every app frozen into the firmware.

        In *folder*, each subfolder holding an ``app.json`` is an app. The
        folder is a package, named for it, and each app is a module in it:
        ``apps/clock`` is imported as ``apps.clock``, so an app can have the
        name of any library without either hiding the other. The folder
        needs an ``__init__.py``: when it has none, scan() makes one, or
        where it can't (a read-only filesystem) says to add one and carries
        on with the folder as a namespace package. The folder's parent goes
        on the end of ``sys.path``.

        Apps frozen into the firmware come from the generated module
        ``_appkit_apps``, frozen as the package ``frozen_apps`` (see
        ``applibs.app.index``). An app in *folder* and frozen too is the one in
        *folder*, so an install there updates a frozen app. On CPython, where
        *folder* doesn't exist, the apps come from the installed package of
        its name (``pip install omnipython-apps`` puts them in ``apps``).

        An ``app.json`` with ``"script": "<module>"`` is a plain script (see
        `add_script`), looked for in its own folder first. An app whose
        ``"needs"`` names something this interpreter lacks (see `lacks`) is
        left out, with a line saying why, so a home screen never offers an
        app that can't start: Terminal, which needs ``os.dupterm``, isn't on
        CircuitPython's home screen. So is one whose ``"screen"`` is bigger
        than the display (see `too_small`). Why each was left out is kept in
        `left_out`, and `switch` gives that reason for it. An app named in
        `RETIRED` is left out as well, and isn't in `left_out`: it isn't
        one of the apps any more. Returns the apps' ``app.json`` contents, by
        name.

        Raises:
            OSError: There is no *folder*, no frozen app and, on CPython, no
                installed package of the folder's name; or there are no apps
                in any of them, as when *folder* is relative and the current
                folder holds an ``apps`` folder that isn't one.
        """
        parent, package = _split_folder(folder)
        sources = []
        entries = _read_folder(folder)
        if entries is not None:
            if not _identifier(package):
                raise ValueError("the apps folder %r can't be a package: name it like a module, as in apps" % (folder,))
            if any(not info.get("script") for _, info, _ in entries):
                _ensure_init(folder, package)
            if parent not in sys.path:
                sys.path.append(parent)
            sources.append((package, entries))
        elif sys.implementation.name == "cpython" and _identifier(package):
            installed = _installed(package)
            if installed:
                sources.append((package, installed))
        try:
            index = _import("_appkit_apps")
        except ImportError:
            index = None
        if index is not None:
            frozen = getattr(index, "PACKAGE", "apps")
            if sources and frozen == sources[0][0]:
                # An index from before frozen apps had a package of their own:
                # the folder's package hides it.
                _say("the frozen apps are left out: their package %s is the folder %r" % (frozen, folder))
            else:
                sources.append((frozen, [(entry, info, None) for entry, info in index.APPS]))
        if not sources:
            raise OSError("no apps: there is no folder %r and no _appkit_apps module" % (folder,))
        if not any(entries for _, entries in sources):
            # A folder of this name that isn't an apps folder (a checkout of
            # the apps repository, say) would otherwise give an empty Home.
            raise OSError("no apps: no folder in %r has an app.json, and nothing is frozen in; pass the folder that holds the apps" % (folder,))
        found = {}
        present = [info.get("name", entry) for _, entries in sources for entry, info, _ in entries]
        for package, entries in sources:
            for entry, info, path in entries:
                name = info.get("name", entry)
                if name in found:
                    continue  # the folder's copy comes first
                if RENAMED.get(name) in present:
                    # An install of the new name leaves the old folder behind.
                    _say("%s is left out: it's %s now" % (name, RENAMED[name]))
                    continue
                if name in RETIRED:
                    _say("%s is left out: it's no longer one of the apps" % (name,))
                    continue
                missing = lacks(info.get("needs"))
                if missing is not None:
                    missing = "%s, which %s doesn't have" % (missing, sys.implementation.name)
                else:
                    missing = too_small(info.get("screen"))
                if missing is not None:
                    self.left_out[name] = missing
                    _say("%s is left out: it needs %s" % (name, missing))
                    continue
                self.left_out.pop(name, None)
                script = info.get("script")
                if script:
                    self.add_script(name, script, path)
                else:
                    self.add(name, package + "." + entry)
                found[name] = info
        self.info.update(found)
        return found

    @property
    def names(self):
        """List registered names in order. Membership also accepts old names
        whose replacements are registered, so an older main.py can find them.
        """
        return _AppNames(self._order)

    @property
    def home(self):
        """The Home app's current name, even when configured by an old name."""
        return self._known(self._home)

    @home.setter
    def home(self, name):
        self._home = name

    # -- hidden apps ------------------------------------------------------

    def hide(self, name, reason=""):
        """Keep app *name* off Home's pages, remembering *reason* (why it
        can't run here) to show in the Show apps app. Only a person
        hides an app; the list is saved in the data root for the whole
        device. It changes only what Home shows: `request` and scripts still
        run a hidden app."""
        hidden = self.hidden()
        hidden[name] = reason
        _save_hidden(hidden)
        self._hidden = hidden

    def unhide(self, name):
        """Put app *name* back on Home's pages."""
        hidden = self.hidden()
        if name not in hidden:
            return
        del hidden[name]
        _save_hidden(hidden)
        self._hidden = hidden

    def hidden(self):
        """The hidden apps, as a dict of name to the reason given; a copy."""
        if self._hidden is None:
            self._hidden = {
                self._known(name): why for name, why in _load_hidden().items()
                if name not in _FOLDED or self._known(name) == name
            }
        return dict(self._hidden)

    # -- heap -----------------------------------------------------------

    def _measure_baseline(self):
        if self.baseline is not None:
            return
        free = mem_free()
        # The threshold is a quarter of the block, so finding it to within
        # 1/64 of the cap is plenty, and takes six tries where 64 B took 14.
        block = largest_free_block(PROBE_LIMIT, PROBE_LIMIT >> 6)
        self.baseline = (free, block)
        self.baseline_held = _services_held()
        if free is not None:
            if self.min_free is None:
                self.min_free = free // 2
                self._free_measured = True
            if self.min_block is None:
                self.min_block = self._start_block = block // 4

    def rebase(self, taken):
        """Count what the device set up after the first app started as if it
        had been there when the baseline was measured: *taken* bytes come off
        the baseline's free heap, and off *min_free* with it when that was
        measured rather than given, and what the services hold now is what
        they held then. The shell calls it once the connections and services
        it held back for the first frame are up (`applibs.app.shell.Shell.connect`).
        It does nothing before the baseline, or where the heap can't be read."""
        if self.baseline is None or self.baseline[0] is None:
            return
        free = max(0, self.baseline[0] - max(0, taken))
        self.baseline = (free, self.baseline[1])
        if self._free_measured:
            self.min_free = free // 2
        self.baseline_held = _services_held()

    def _settle_block(self):
        # At the start, on an ESP32 with PSRAM, the largest block counts PSRAM
        # the heap could still grow into. What the program allocates outside
        # the heap once it runs (a framebuffer, a Bluetooth ring) can take that
        # PSRAM for good, and a restart takes it again, so no restart brings
        # the block back. So at the first switch, if the block measured at the
        # start can't be had, it's halved until it can, and the threshold
        # becomes a quarter of that: one allocation a step, where measuring
        # the block exactly would take seconds of searching in PSRAM.
        start = self._start_block
        self._start_block = None
        if start is None or self.min_block != start or _can_allocate(start):
            return
        n = start // 2
        while n >= _SETTLE_FLOOR and not _can_allocate(n):
            n //= 2
        if n >= _SETTLE_FLOOR:
            self.min_block = n // 4

    def heap(self):
        """``(free, largest_free_block)`` now, or ``(None, None)`` on CPython."""
        free = mem_free()
        if free is None:
            return None, None
        return free, largest_free_block()

    def _low(self, free):
        if free is None:
            return None
        need = self.min_free
        # What the services took since the baseline, or gave back (less than
        # 0), is theirs to hold and no app's leak: the line moves with what
        # it leaves, so it stays as far below the heap as it was.
        held = _services_held() - self.baseline_held
        base = self.baseline[0] if self.baseline is not None else None
        if need is not None and held and base:
            need = need * max(0, base - held) // base
        if need is not None and free < need and not _can_gather(need):
            if held:
                return "free heap %d B is below %d B (%d B, moved for what the services hold)" % (free, need, self.min_free)
            return "free heap %d B is below %d B" % (free, need)
        if self.min_block and not _can_allocate(self.min_block):
            return "no free block of %d B" % (self.min_block,)
        return None

    # -- starting and switching ---------------------------------------------

    def boot(self, default=None):
        """Start the app a restart asked for, else *default*, else ``home``.

        Call it once, where the program starts (``main.py`` on a board).
        Returns the name of the app it started. An app that opens on a
        second screen not reached yet starts once it is (`Shell.wait_for`).
        """
        pending = None
        try:
            pending = take_next()
        except Exception as exc:
            _say("could not read the pending app: %s" % (exc,))
        if pending is not None and pending[0].startswith(SCRIPT):
            _say(
                "a script was pending (%r) and nothing ran it: call applibs.app.run_pending_script() "
                "first thing in main.py" % (pending[0][len(SCRIPT) :],)
            )
            pending = None
        if pending is not None and self._known(pending[0]) in self._apps:
            name, self.restarts = pending
            self._streak = self.restarts
            # A script app named by its app name (a page's ?app=bitworld)
            # runs as Home runs it: `switch` restarts into the script.
            _say("%s %r" % ("starting the script app" if name in self._scripts else "restarted into", name))
        else:
            name = default or self.home
            if name is None:
                if not self._apps:
                    raise ValueError("no apps registered")
                name = self.names[0]
        wait = getattr(self.shell, "wait_for", None)
        known = self._known(name)
        if wait is not None and known not in self._scripts and wait(known, lambda: self._waited(name)):
            return known  # the shell starts it once the second screen is reached
        self.switch(name)
        return known

    def _waited(self, name):
        # `boot` held *name* back for the second screen (`Shell.wait_for`):
        # start it now, unless something else has been started meanwhile.
        if self.scope is None and self._pending is None:
            self.request(name)

    def start(self, name):
        """Start app *name*; the same as `switch`."""
        self.switch(name)

    def request(self, name, at=None):
        """Switch to *name* at the next safe point, after the current callback.

        This is what an app calls (``scope.switch(name)``) from its own timer
        or event callback, so it isn't closed while it is still running.
        *at* says where in the app to open, for an app that reads its
        scope's ``at`` (Settings opens that page). A restart into the app
        for a low heap doesn't carry it, and the app opens as it usually does.
        """
        if at is None and name not in self._apps:
            at = _RENAMED_AT.get(name)
        name = self._known(name)
        if name not in self._apps:
            raise ValueError(self._no_app(name))
        # Under a hold: a host that delivers between bytecodes could otherwise
        # fire it before the name is stored. The hold's end delivers what is
        # due, and a pause of a millisecond inside it makes the timer due:
        # `_requesting` has `_on_request` put that delivery off, so the switch
        # never runs inside the call that asked for it.
        self._requesting += 1
        try:
            with multimer.hold():
                self._cancel_request()
                self._pending = name
                self._at = at
                a, b = self._request_timers
                t = b if self._firing is a else a
                t.init(mode=multimer.Timer.ONE_SHOT, period=1, callback=self._on_request_cb)
        finally:
            self._requesting -= 1

    def _known(self, name):
        # An app's old name opens it under its new one, unless an app still
        # goes by the old name here.
        return name if name in self._apps else current_name(name)

    def _no_app(self, name):
        reason = self.left_out.get(name)
        if reason is not None:
            return "%s can't open here: it needs %s" % (name, reason)
        return "no app named %r" % (name,)

    def _on_request(self, timer):
        name = self._pending
        if name is None:
            return
        if self._requesting:
            # delivered as `request` let go of its hold: come back after it returns
            a, b = self._request_timers
            (b if timer is a else a).init(mode=multimer.Timer.ONE_SHOT, period=1, callback=self._on_request_cb)
            return
        self._firing = timer
        try:
            if self.scope is not None and _HEAP and name not in self._scripts:
                # Close the app now, and check the heap and start the next one
                # once the calls that delivered this one have returned. Where
                # an interpreter keeps a call's frame on the heap, those calls
                # began while the old app ran, so their frames sit among its
                # objects, and while they last they split the free space the
                # check measures. The main loop's next turn has none of them
                # below it; without the loop, a scheduled call has fewer.
                t0 = multimer.ticks_ms()
                self._closed = (t0,) + self._close_running()
                if not foreground.next_turn(self._resume_cb, False):
                    try:
                        multimer.schedule(self._resume_cb, True)
                    except RuntimeError:  # the scheduler's queue is full
                        self.request(name)
                return
            self.switch(name)
        finally:
            self._firing = None

    def _resume(self, scheduled):
        # The second half of a request `_on_request` began: the old app is
        # closed, so check the heap and start the next one, unless a newer
        # request's switch already has. *scheduled* is True from a scheduled
        # call, which swallows a soft reset as a timer callback does.
        global _resuming
        name = self._pending
        if name is None or self._closed is None:
            return
        _resuming = scheduled
        try:
            self.switch(name)
        finally:
            _resuming = False

    def _cancel_request(self):
        self._pending = None
        for t in self._request_timers:
            t.deinit()

    def switch(self, name):
        """Close the running app and start app *name*.

        In-process unless the heap check or the old app's close() says
        otherwise; then the program restarts into *name* (see the module
        docstring). Returns ``"start"``, ``"switch"`` or ``"restart"``
        (the last only where a restart returns at all: a browser), or None
        once the program has quit: nothing starts after that.
        """
        at = _RENAMED_AT.get(name) if name not in self._apps else None
        name = self._known(name)
        if name not in self._apps:
            raise ValueError(self._no_app(name))
        if self._restarting:
            return "restart"
        if self._quit():
            # The window closed while the program was starting: there is
            # nothing left to start on.
            self._cancel_request()
            return None
        self._cancel_request()
        if name in self._scripts:
            return self._run_script(name)
        closed = self._closed
        self._closed = None
        if closed is not None:  # a request closed the app already
            t0, reason, free = closed
            how = "switch"
        elif self.scope is not None:
            t0 = multimer.ticks_ms()
            reason, free = self._close_running()
            how = "switch"
        else:
            t0 = multimer.ticks_ms()
            reason = free = None
            how = "start"
        if free is None:
            # Before the baseline: its probe allocates, and a buffer it leaves
            # briefly reachable mustn't count against the first app.
            free = mem_free()
        self._measure_baseline()
        if how == "switch":
            self._settle_block()
        if reason is None:
            reason = self._low(free)
        if reason is not None and _shed_services():
            free = mem_free()
            reason = self._low(free)
        if reason is not None:
            if self._restart(name, reason):
                return "restart"
        try:
            if at is not None:
                self._at = at
            if not self._start(name):
                return None
        except MemoryError as exc:
            # A restart gives the app a fresh heap. Where it had one already,
            # another restart ends the same way: it doesn't fit, so go Home.
            fresh = how == "start" and self._streak > 0
            if not fresh and self._restart(name, "%s starting %r" % (type(exc).__name__, name)):
                return "restart"
            if self.home is None or name == self.home:
                raise
            _say("%r doesn't fit in memory here; starting %r" % (name, self.home))
            _print_exc(exc)
            self._start(self.home)
            name = self.home
        except Exception as exc:
            if self.home is None or name == self.home:
                raise
            _say("%r failed to start; starting %r" % (name, self.home))
            _print_exc(exc)
            self._start(self.home)
            name = self.home
        if reason is None:
            self._streak = 0
        if how == "switch":
            self.switches += 1
        self.last = (how, multimer.ticks_diff(multimer.ticks_ms(), t0), free)
        return how

    def _close_running(self):
        """Close the running app; return ``(reason to restart or None, free heap after)``."""
        old = self.scope
        self.scope = None
        self.current = None
        reason = None
        try:
            problems = old.close()
        except Exception as exc:
            problems = [_error("close() of %r raised" % (old.name,), exc)]
        self.problems = list(problems)
        if problems:
            reason = "%r did not close cleanly: %s" % (old.name, problems[0])
        # close() has just collected and read it.
        return reason, getattr(old, "free_after_close", None)

    def _run_script(self, name):
        """Close the running app and restart the program into script *name*."""
        module, path = self._scripts[name]
        self._closed = None
        old = self.scope
        self.scope = None
        self.current = None
        if old is not None:
            try:
                self.problems = list(old.close())
            except Exception as exc:
                self.problems = [_error("close() of %r raised" % (old.name,), exc)]
        old = None
        _say("restarting into the script %r" % (name,))
        try:
            self._restarting = True
            restart_into(SCRIPT + module, 1, path)
        except Exception as exc:
            self._restarting = False
            _say("could not restart into %r: %s" % (name, exc))
            if self.home is None or self.home == name or self.home in self._scripts:
                raise
            self._start(self.home)
            return "start"
        self.last = ("restart", None, None)
        return "restart"

    def _restart(self, name, reason):
        """Restart into *name*; False (and carry on in-process) when that isn't allowed."""
        if self._quit():
            return False  # and `_start` starts nothing
        if self._streak >= self.max_restarts:
            _say("%s; not restarting (%d restarts in a row)" % (reason, self._streak))
            return False
        _say("%s; restarting into %r" % (reason, name))
        try:
            self._restarting = True
            restart_into(name, self._streak + 1)
        except Exception as exc:
            self._restarting = False
            _say("could not restart: %s" % (exc,))
            return False
        self.last = ("restart", None, None)
        return True

    def _start(self, name):
        """Start app *name*; False when the program has quit and nothing starts."""
        modname = self._apps[name]
        # No timer runs until the app is built: not its own, and not the one
        # that reads a closed window. A quit read in the middle would close
        # the scope under the import (taking the module out of sys.modules)
        # or close the display under main(); it waits for the hold's end,
        # and then closes a finished app.
        with multimer.hold():
            if self._quit():
                return False
            scope = AppScope(self.app, name, modules=(modname,))
            scope.launcher = self
            scope.at, self._at = self._at, None
            self.scope = scope
            self.current = name
            try:
                if self.shell is not None:
                    self.shell.prepare(scope)
                main = _import(modname).main
                main(scope)
                # Not held here when a quit closes the app at the hold's end.
                main = None
            except BaseException:
                self.scope = None
                self.current = None
                main = None
                scope.close()
                raise
            finally:
                built = getattr(self.shell, "built", None)
                if built is not None:
                    built(scope)
        return True

    def _quit(self):
        """True once the program has quit: its display is gone."""
        return self.app is not None and self.app.quit_requested

    def stop(self):
        """Close the running app and cancel a pending switch."""
        self._cancel_request()
        self._at = None
        self._closed = None
        old = self.scope
        self.scope = None
        self.current = None
        if old is not None:
            self.problems = list(old.close())
        return self.problems


# -- the restart command --------------------------------------------------------


_SAFE = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_./=:,+@%"


def _quote(arg):
    if arg and all(c in _SAFE for c in arg):
        return arg
    return "'" + arg.replace("'", "'\"'\"'") + "'"


def _take_flag(path):
    import os

    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _quote_windows(arg):
    if arg and not any(c in arg for c in ' \t"&|<>^%'):
        return arg
    return '"' + arg.replace('"', '\\"') + '"'


def supervise(cmd):
    """Run *cmd*, and again each time it exits asking for a restart.

    A restart is asked for by exit code 75, or by the file named in the
    child's ``APPKIT_RESTART_FILE`` (the exit code can be lost when the
    restart comes from inside a callback). Returns the exit code it finally
    ends with. The child sees ``OMNIPYTHON_SUPERVISED=1``.
    """
    if not cmd:
        raise ValueError("no command to run")
    flag = _state_path() + ".restart"
    while True:
        _take_flag(flag)  # a stale one from a run that died
        if MICROPYTHON:
            import os

            # The child inherits these; they would be shell syntax otherwise,
            # which cmd.exe doesn't have.
            os.putenv("OMNIPYTHON_SUPERVISED", "1")
            os.putenv("APPKIT_RESTART_FILE", flag)
            if sys.platform == "win32":
                # cmd.exe /c drops the first and last quote of the line, so
                # give it a pair of its own. Its status is the exit code.
                code = os.system('"' + " ".join(_quote_windows(a) for a in cmd) + '"')
            else:
                status = os.system(" ".join(_quote(a) for a in cmd))
                code = (status >> 8) & 0xFF if status & 0x7F == 0 else 128 + (status & 0x7F)
        else:
            import os
            import subprocess

            env = dict(os.environ)
            env["OMNIPYTHON_SUPERVISED"] = "1"
            env["APPKIT_RESTART_FILE"] = flag
            code = subprocess.call(cmd, env=env)
        asked = _take_flag(flag)
        if code != RESTART_EXIT_CODE and not asked:
            return code


def rerun_command(name=None, folder="apps", data_root=None, bar=True):
    """The command line that starts this desktop MicroPython program again.

    A script (``micropython main.py``) runs again as it was started, and a
    module (``-m``) the same. A ``-c`` command can't be read back, so it
    becomes ``applibs.app.run()`` with these arguments. The heap is the size this
    one has, so an ``-X heapsize`` carries over. The interpreter is
    ``sys.executable``, or where the port doesn't say (Windows) its name,
    found on ``PATH`` as the install guide puts it there.
    """
    import gc

    exe = getattr(sys, "executable", None) or (sys.implementation.name + (".exe" if sys.platform == "win32" else ""))
    # What gc reports leaves out the heap's own tables, about 1.2%: add them
    # back and round up, so the child's heap is never the smaller.
    heap = (gc.mem_free() + gc.mem_alloc()) * 259 // 256
    cmd = [exe, "-X", "heapsize=%d" % ((heap + 0xFFFF) & ~0xFFFF)]
    argv = list(sys.argv)
    if not argv or argv[0] in ("", "-c"):
        return cmd + ["-c", "import applibs.app; applibs.app.run(%r, %r, data_root=%r, bar=%r)" % (name, folder, data_root, bar)]
    if argv[0].endswith(".py") or argv[0].endswith(".mpy"):
        return cmd + argv
    return cmd + ["-m"] + argv


def run_supervised(name=None, folder="apps", data_root=None, bar=True):
    """On desktop MicroPython, run this program again as a child under
    `supervise`, so its restarts (into a script app, or after a low heap)
    happen as a board's do, and end with the child's exit code.

    Returns False at once where there's nothing to do: another host, a
    program already supervised, or a port with no ``os.system``.
    """
    import os

    if host() != "desktop" or data._getenv("OMNIPYTHON_SUPERVISED") or not hasattr(os, "system"):
        return False
    if data_root is not None:
        data.set_root(data_root)
    code = supervise(rerun_command(name, folder, data_root, bar))
    # The same as a restart's way out: nothing may keep this process alive.
    foreground.stop()
    multimer.stop_all()
    multimer.keepalive(False)
    sys.exit(code)


def main(argv=None):
    """``python -m applibs.app.launcher [--] <command>``: run a launcher program,
    restarting it whenever it asks."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print("usage: python -m applibs.app.launcher [--] <command ...>")
        print("Runs <command> and starts it again each time it exits with code %d," % RESTART_EXIT_CODE)
        print("which is how an applibs.app launcher program restarts into another app.")
        return 0 if argv else 2
    return supervise(argv)


if __name__ == "__main__":
    sys.exit(main())
