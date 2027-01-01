# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A board's Home is drawn before its slower connections and its services.

On a board (`applibs.app.shell.DEFER`), a Shell with the bar registers the
network (`applibs.app.connections.start`), loads saved choices early where
plug and play needs them, and leaves the rest of the
connections, the host keyboard, Bluetooth input and the services for
`Shell.connect`: at the loop's turn after the first frame, in the order
they've always come in, then what waits on them (`Shell.when_connected`).
An app other than Home, whether a restart starts it (`Shell.wait_for`) or
it's switched to (`Shell.prepare`), and the picker get them first. A real
Launcher and Shell boot into the apps in ``sample_screen`` with stand-in
providers and services.

    python tests/appkit/firstframe_contract.py
    micropython tests/appkit/firstframe_contract.py

``FIRSTFRAME_PLANT=<name>`` breaks it one way, and the checks must then
fail. Exits 1 if a check fails, 2 if something it needs isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
sys.path.insert(0, _HERE)
import _omnilib  # noqa: E402

_LIB = _omnilib.find(_ROOT)
_OMNI = _up(_LIB)
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS, _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))  # ttfio over freetype-py
sys.path[:0] = _PATHS

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl  # noqa: F401
except ImportError as e:
    print("can't run the first frame checks:", e)
    sys.exit(2)

import multimer

import _headless

PLANT = os.getenv("FIRSTFRAME_PLANT")
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAILED:", what)


_headless.display(480, 320)

from appdev import App  # noqa: E402
from applibs.app import connections, foreground, services  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app import shell as S  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402

log = []
made = [0]  # each boot's providers get names of their own, in the one registry


def _name(base):
    made[0] += 1
    return "%s%d" % (base, made[0])


class Listed(endpointkit.Provider):
    def __init__(self, kind, name, found):
        endpointkit.Provider.__init__(self, kind, name)
        self.found = found

    def scan(self):
        return [self.endpoint(i, label) for i, label in self.found]


def _net(registry):
    log.append("net")
    registry.register(Listed("net", _name("net"), [("home", "Home")]))


def _rest(registry):
    log.append("register")
    registry.register(Listed("audio.out", _name("spk"), [("den", "Den speaker")]))


# The network is what `start` registers; the rest waits.
connections._wifi = lambda: True
import endpointkit.providers  # noqa: E402

endpointkit.providers.wifi = type("Wifinet", (), {"register": staticmethod(_net)})
sys.modules["endpointkit.providers.wifi"] = endpointkit.providers.wifi
connections.BOARD_PROVIDERS = connections.HOST_PROVIDERS = [("rest", _rest)]
connections.remember_in_data = lambda registry, path=None: log.append("kept") or True


def _boot(app, storage=None, names=None):
    log.append("services" if names is None else "services:" + ",".join(names))
    return [] if names is not None else ["stand-in"]


services.boot = _boot
Shell.make_inputs = lambda self: log.append("inputs") or True
S.DEFER = True

# -- plants: each must make a check fail -------------------------------------

if PLANT == "no_defer":
    S.DEFER = False
elif PLANT == "connects_while_booting":
    foreground.serving = lambda: True
elif PLANT == "never_connects":
    Shell._first_frame = lambda self, timer: None
elif PLANT == "app_before_connect":
    _prepare = Shell.prepare

    def _no_connect_prepare(self, scope):
        self.connect = lambda: None
        try:
            _prepare(self, scope)
        finally:
            del self.connect

    Shell.prepare = _no_connect_prepare
elif PLANT == "services_first":
    _connect = Shell.connect

    def _services_first(self):
        if not self._connected:
            self.services = self.start_services()
        _connect(self)

    Shell.connect = _services_first
elif PLANT == "waiters_early":
    Shell.when_connected = lambda self, fn: fn()
elif PLANT == "threshold_unmoved":
    _rebase_plain = L.Launcher.rebase

    def _keep_threshold(self, taken):
        keep = self.min_free
        _rebase_plain(self, taken)
        self.min_free = keep

    L.Launcher.rebase = _keep_threshold
elif PLANT == "no_rebase":
    L.Launcher.rebase = lambda self, taken: None
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)
if PLANT:
    print("PLANTED", PLANT)


def settle(n=6):
    for _ in range(n):
        multimer.sleep_ms(20)
        _headless.advance(20)


def fresh():
    """A new boot: nothing registered, nothing started."""
    del connections._done[:]
    del connections._todo[:]
    del log[:]


app = App.current() or App()
APPS = {"home": "sample_screen.home", "drawn": "sample_screen.drawn"}
rebased = []
EARLY_STORE = getattr(endpointkit.registry, "auto", None) is not None
FIRST = ["services:synth", "net"] + (["kept"] if EARLY_STORE else [])
REST = ["register"] + ([] if EARLY_STORE else ["kept"]) + ["inputs", "services", "rebase"]
_rebase = L.Launcher.rebase


def _record_rebase(self, taken):
    rebased.append(taken)
    log.append("rebase")
    _rebase(self, taken)


if PLANT != "no_rebase":
    L.Launcher.rebase = _record_rebase

# -- Home at boot: drawn first, then the rest at the loop's next turn -----------

fresh()
la = L.Launcher(app, APPS, home="home")
la.shell = sh = Shell(la, bar=True)
check(log == FIRST, "the shell starts the synth and registers only the network provider: %r" % (log,))
check(connections.pending() and sh.services == [] and not sh.inputs, "the rest waits")
waited = []
sh.when_connected(lambda: waited.append(list(log)))
check(waited == [], "what waits for it isn't called yet")
check(la.boot() == "home", "Home is booted")
settle()
check(la.current == "home", "Home is running: %r" % (la.current,))
check(log == FIRST, "and nothing more is set up while the program is still booting: %r" % (log,))

base = la.baseline
foreground._serving = True  # what `serve` sets as its loop starts
settle()
check(log == FIRST, "the first frame is drawn before anything more: %r" % (log,))
foreground._run_turns()  # the loop's next turn
foreground._serving = False
check(log == FIRST + REST,
      "the remaining providers, host keys, Bluetooth input and services start in order: %r" % (log,))
check(sh.services == ["stand-in"] and not connections.pending(), "the services the shell started are kept: %r" % (sh.services,))
check(waited == [FIRST + REST], "and what waited is called once it's all up: %r" % (waited,))
check(len(rebased) == 1 and rebased[0] >= 0, "the launcher's heap baseline counts what it took: %r" % (rebased,))
if base is not None and base[0] is not None:  # a heap that can be read: MicroPython
    check(la.baseline[0] == base[0] - rebased[0] and la.min_free == la.baseline[0] // 2,
          "its free heap and the threshold drawn from it move by that much: %r -> %r, %r" % (base, la.baseline, la.min_free))
n = len(log)
sh.connect()
sh.when_connected(lambda: log.append("later"))
check(log[n:] == ["later"], "connecting again does nothing, and a later wait is called at once: %r" % (log[n:],))
settle()

# -- an app a restart starts: connected before it's held for a second screen ---

fresh()
la = L.Launcher(app, APPS, home="home")
la.shell = sh = Shell(la, bar=True)
sh.wait_for("drawn", lambda: None)
check(log[len(FIRST):] == REST[:-1], "an app a restart starts gets the rest before it's started: %r" % (log,))

# -- switched to before the first frame: connected before the app is prepared --

fresh()
la = L.Launcher(app, APPS, home="home")
la.shell = sh = Shell(la, bar=True)
la.switch("drawn")
settle()
check(la.current == "drawn" and log[len(FIRST):] == REST, "an app switched to first gets the rest before it's prepared: %r" % (log,))

# -- the picker opened before the first frame ---------------------------------

fresh()
la = L.Launcher(app, APPS, home="home")
la.shell = sh = Shell(la, bar=True)
la.switch("home")
settle()
check(log[len(FIRST):] == [], "Home alone sets up nothing more: %r" % (log,))
del log[len(FIRST):]
sh.open_picker()
settle()
check(log[len(FIRST):] == REST, "the picker gets the rest before it lists anything: %r" % (log,))

if failures:
    print("%d checks failed" % len(failures))
    sys.exit(1)
print("first frame: all checks passed on", sys.implementation.name)
