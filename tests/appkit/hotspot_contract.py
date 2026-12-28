# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""``applibs.app.services`` and the Share a hotspot service, on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/hotspot_contract.py
    python tests/appkit/hotspot_contract.py --plant=off-leaves-it   # must FAIL

A stand-in ``wifi_manager`` and ``network`` play the board's radio. It prints
one PASS/FAIL line per check and exits non-zero on any failure.
``--plant=NAME`` breaks the service in one known way first (see ``PLANTS``),
and the check that guards against it must fail.

It needs a folder to write in, from ``APPKIT_TEST_DIR``.
"""

import sys

try:
    _here = __file__
except NameError:  # pragma: no cover
    _here = sys.argv[0]
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path.insert(0, _dir)
sys.path.insert(0, _dir + _sep + ".." + _sep + ".." + _sep + "lib")

import json
import os

from applibs.app import data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/hotspot-data"


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class WifiManager:
    """wifi_manager's hotspot, as far as the service uses it."""

    HOTSPOT_NAME_MAX = 32
    HOTSPOT_PASSWORD_MAX = 63

    def __init__(self):
        self.kept = {"name": "board", "password": "made-once"}
        self.ap = False
        self.started = []  # the (name, password) of each start
        self.station = "kitchen"
        self.refuse = None  # a reason the access point won't start

    def hotspot(self):
        return dict(self.kept)

    def set_hotspot(self, name=None, password=None):
        if password is not None and len(password) < 8:
            raise ValueError("a hotspot's password is 8 to 63 characters")
        if name is not None:
            self.kept["name"] = name or "board"
        if password is not None:
            self.kept["password"] = password

    def start_hotspot(self):
        if self.refuse:
            raise OSError(self.refuse)
        self.ap = True
        self.started.append((self.kept["name"], self.kept["password"]))
        return "192.168.4.1"

    def stop_hotspot(self):
        self.ap = False

    def hotspot_status(self):
        on = self.ap
        return {"on": on, "address": "192.168.4.1" if on else None, "joined": 1 if on else 0, "station": self.station}


class Network:
    STA_IF = 0
    AP_IF = 1


class Timer:
    def __init__(self, ms, cb):
        self.ms = ms
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    def __init__(self):
        self.timers = []

    def every(self, ms, cb):
        t = Timer(ms, cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        return self.every(ms, cb)


WM = WifiManager()


def board():
    """A fresh pretend board: its radio, the services' state and the data folder."""
    global WM
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)
    except OSError:
        pass
    WM = WifiManager()
    sys.modules["wifi_manager"] = WM
    sys.modules["network"] = Network
    sys.modules["board_peripherals"] = type("BoardPeripherals", (), {"PERIPHERALS": {"wlan"}})
    app = App()
    services.boot(app)
    return app


def saved():
    try:
        with open(ROOT + "/" + services.FILE) as f:
            return json.loads(f.read())
    except OSError:
        return {}


# -- the checks ------------------------------------------------------------------


@check
def boot_starts_nothing_and_imports_nothing():
    board()
    expect(services.get("hotspot") is None, "a service started with nothing saved")
    expect("applibs.app.hotspot" not in sys.modules, "boot imported a service that's off")
    expect(not WM.ap and saved() == {}, "boot started the access point, or wrote %r" % saved())


@check
def it_isnt_offered_without_an_access_point():
    board()
    del sys.modules["network"]
    try:
        expect(not services.available("hotspot"), "offered on firmware with no access point")
    finally:
        sys.modules["network"] = Network
    sys.modules["wifi_manager"] = object()  # a wifi_manager from before the hotspot
    try:
        expect(not services.available("hotspot"), "offered with a wifi_manager that can't share one")
    finally:
        sys.modules["wifi_manager"] = WM
    expect(services.available("hotspot"), "not offered with both")
    expect(services.service_class("hotspot").page == "Network", "not on the Network page")


@check
def on_starts_it_with_the_kept_name_and_leaves_the_station():
    board()
    svc = services.enable("hotspot", True)
    expect(WM.ap and WM.started == [("board", "made-once")], "started %r" % WM.started)
    expect(svc.address == "192.168.4.1", "address %r" % svc.address)
    expect(saved() == {"hotspot": {"on": True}}, "saved %r" % saved())
    status = svc.status()
    expect(status["on"] and status["station"] == "kitchen", "status %r" % status)
    expect(not [t for t in svc._timers if t.running], "it runs a timer it doesn't need")


@check
def off_ends_it():
    app = board()
    services.enable("hotspot", True)
    services.enable("hotspot", False)
    expect(not WM.ap, "the access point is still up: phones stay on it")
    expect(services.get("hotspot") is None and saved() == {}, "saved %r" % saved())
    expect(not [t for t in app.timers if t.running], "a timer outlived it")


@check
def a_refused_start_stays_off_and_says_why():
    board()
    WM.refuse = "the radio is busy"
    try:
        services.enable("hotspot", True)
    except OSError as exc:
        expect("radio is busy" in str(exc), "said %r" % (str(exc),))
    else:
        raise AssertionError("turning it on didn't say it failed")
    expect(services.get("hotspot") is None and not WM.ap, "it counts as on")
    expect(saved() == {}, "an on that failed was kept: %r" % saved())


@check
def a_new_password_restarts_a_running_hotspot():
    board()
    from applibs.app import hotspot as H

    expect(H.keep("Porch", "long-enough") == "Saved.", "saving with it off")
    expect(not WM.ap and WM.started == [], "saving started it")
    services.enable("hotspot", True)
    said = H.keep("Porch", "another-one")
    expect(WM.ap and WM.started[-1] == ("Porch", "another-one"), "started %r" % WM.started)
    expect("join again" in said, "said %r" % said)
    said = H.keep("Porch", "short")
    expect(said.startswith("Not saved") and WM.kept["password"] == "another-one", "said %r" % said)


@check
def a_restart_brings_it_back():
    board()
    services.enable("hotspot", True)
    services._reset()  # what a restart forgets; the settings file stays
    WM.ap = False
    started = services.boot(App())
    expect("hotspot" in started and WM.ap, "started %r" % started)


# -- planted faults: each must make its check fail ---------------------------------


def _plant_off_leaves_it():
    from applibs.app import hotspot as H

    H.Hotspot.stop = services.Service.stop


def _plant_eager_boot():
    import applibs.app.hotspot  # noqa: F401


def _plant_swallowed_failure():
    from applibs.app import hotspot as H

    first = H.Hotspot.start

    def start(self):
        try:
            first(self)
        except OSError:
            pass

    H.Hotspot.start = start


PLANTS = {
    "off-leaves-it": (_plant_off_leaves_it, "off_ends_it"),
    "eager-boot": (_plant_eager_boot, "boot_starts_nothing_and_imports_nothing"),
    "swallowed-failure": (_plant_swallowed_failure, "a_refused_start_stays_off_and_says_why"),
}


def run(only=None):
    failed = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, "-", repr(exc))
        else:
            print("PASS", fn.__name__)
    total = len(only) if only else len(TESTS)
    print("{} checks, {} failed ({})".format(total, failed, sys.implementation.name))
    return failed


def main(argv):
    data.set_root(ROOT)
    data.makedirs(ROOT)
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            name = arg.split("=", 1)[1]
            plant, target = PLANTS[name]
            sys.modules["wifi_manager"] = WM
            sys.modules["network"] = Network
            plant()
            only.append(target)
            print("PLANTED", name, "->", target)
        else:
            only.append(arg)
    code = 1 if run(only) else 0
    services._reset()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
