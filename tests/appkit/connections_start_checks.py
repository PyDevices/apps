# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""`applibs.app.connections.start`: the network first, the rest after the first frame.

    python connections_start_checks.py          # from tests/appkit, with the harness's paths

A board with Wi-Fi and stand-in providers: speakers under ``audio.out``, a
radio that brings a kind of its own, one whose library isn't installed, and
a port list. `start` must register the network alone; `register` then
registers the rest in the order a single `register` would, so the kinds
and every kind's endpoints are listed the same way, and brings back the
choices kept for them, the radio's new kind among them. It runs in a
process of its own, so the order the kinds became known is this run's.

``CONNECTIONS_START_PLANT=<name>`` breaks it one way, and the checks must
then fail. Exit status 0 when every check passes.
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
sys.path[:0] = [_join(_ROOT, "lib"), _HERE, _TESTS, _join(_OMNI, "packages", "endpointkit"), _LIB]

import json  # noqa: E402

import endpointkit  # noqa: E402
from applibs.app import connections, data  # noqa: E402

FAILS = []
PLANT = os.getenv("CONNECTIONS_START_PLANT")


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


class Listed(endpointkit.Provider):
    def __init__(self, kind, name, found):
        endpointkit.Provider.__init__(self, kind, name)
        self.found = found

    def scan(self):
        return [self.endpoint(i, label) for i, label in self.found]


class Wifinet:
    """The board's network: registered by `start`."""

    @staticmethod
    def register(registry):
        registry.register(Listed("net", "wifi", [("Home", "Home")]))


def speakers(registry):
    registry.register(Listed("audio.out", "spk", [("den", "Den speaker"), ("desk", "Desk speaker")]))


def radio(registry):
    endpointkit.add_kind("walkie", endpointkit.ONE, "Walkie-talkie", "radio")
    registry.register(Listed("walkie", "walkie", [("ch1", "Channel 1"), ("ch2", "Channel 2")]))


def not_installed(registry):
    raise ImportError("no module named 'nothere'")


def ports(registry):
    endpointkit.add_kind("ports", endpointkit.MANY, "Ports", "cable")
    registry.register(Listed("ports", "port", [("a", "Port A")]))
    registry.register(Listed("audio.out", "usb-spk", [("dac", "USB DAC")]))


import endpointkit.providers  # noqa: E402

sys.modules["endpointkit.providers.wifi"] = Wifinet
endpointkit.providers.wifi = Wifinet
connections._wifi = lambda: True
connections.BOARD_PROVIDERS = [("speakers", speakers), ("radio", radio), ("nothere", not_installed), ("ports", ports)]
KEPT = {"audio.out": ["spk:desk"], "walkie": ["walkie:ch2"]}
data.makedirs(data.root())
kept_path = data.join(data.root(), connections.DATA_FILE)
with open(kept_path, "w") as f:
    json.dump(KEPT, f)

# -- plants: each must make a check fail -------------------------------------

if PLANT == "rest_reversed":
    _begin = connections._begin

    def _reversed(registry):
        _begin(registry)
        connections._todo[3].reverse()

    connections._begin = _reversed
elif PLANT == "kept_at_start":
    # The kept choices brought back before the rest's kinds are known.
    _start = connections.start
    _remember = connections.remember_in_data
    _once = []

    def _remember_once(registry, path=None):
        if _once:
            return True
        _once.append(True)
        return _remember(registry, path)

    def _start_and_remember(registry=None):
        names = _start(registry)
        connections.remember_in_data(endpointkit.registry)
        return names

    connections.remember_in_data = _remember_once
    connections.start = _start_and_remember
elif PLANT == "start_finishes":
    _start = connections.start

    def _start_done(registry=None):
        names = _start(registry)
        del connections._todo[:]
        connections._done.append(names)
        return names

    connections.start = _start_done
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)
if PLANT:
    print("PLANTED", PLANT)


def ids(reg, kind):
    return [ep.id for ep in reg.endpoints(kind)]


def listing(reg):
    """What the picker lists: every kind with endpoints, in order, and theirs."""
    return [(k, ids(reg, k)) for k in endpointkit.kinds() if reg.endpoints(k)]


BUILT_IN = endpointkit.kinds()

# -- a board's boot: the network, the first frame, then the rest ------------------

reg = endpointkit.registry
first = connections.start()
check(first == ["wifinet"], "start registers the network alone: %r" % (first,))
check(connections.pending(), "and the rest is still to come")
check([p.name for p in reg.providers()] == ["wifi"], "only the network is listed before the first frame: %r" % [p.name for p in reg.providers()])
check(connections.start() == ["wifinet"] and [p.name for p in reg.providers()] == ["wifi"], "starting again registers nothing more")
# The first frame: the bar polls and reads what's chosen.
reg.poll()
check(reg.selected("audio.out") == [], "nothing is chosen under Audio out yet: %r" % (reg.selected("audio.out"),))
check("walkie" not in endpointkit.kinds(), "and the radio's kind isn't known yet")

names = connections.register()
check(names == ["wifinet", "speakers", "radio", "ports"], "register registers the rest, in order, skipping what isn't installed: %r" % (names,))
check(not connections.pending(), "nothing is left to register")
check([p.name for p in reg.providers()] == ["wifi", "spk", "walkie", "port", "usb-spk"],
      "the providers are registered in the order one register would: %r" % [p.name for p in reg.providers()])
check(endpointkit.kinds() == BUILT_IN + ["walkie", "ports"], "the new kinds come after the built-in ones, in the providers' order: %r" % (endpointkit.kinds(),))
check(listing(reg) == [("audio.out", ["spk:den", "spk:desk", "usb-spk:dac"]), ("net", ["wifi:Home"]), ("walkie", ["walkie:ch1", "walkie:ch2"]), ("ports", ["port:a"])],
      "the picker lists the same kinds and endpoints in the same order: %r" % (listing(reg),))

# The choices kept from before the restart.
check(reg.chosen("audio.out") == ["spk:desk"], "the kept speaker is chosen: %r" % (reg.chosen("audio.out"),))
check([ep.id for ep in reg.selected("audio.out")] == ["spk:desk"], "and found: %r" % ([ep.id for ep in reg.selected("audio.out")],))
check(reg.chosen("walkie") == ["walkie:ch2"], "the radio's channel, a kind registered after the first frame, is chosen: %r" % (reg.chosen("walkie"),))
with open(kept_path) as f:
    on_disk = json.load(f)
check(on_disk == KEPT, "and both are still kept: %r" % (on_disk,))
check(connections.register() == names and connections.start() == names, "calling either again registers nothing more")

# -- one register, as a computer or a browser does ------------------------------

del connections._done[:]
eager = endpointkit.Registry()
connections.register(eager)
check([p.name for p in eager.providers()] == [p.name for p in reg.providers()], "one register lists the same providers: %r" % [p.name for p in eager.providers()])
check(listing(eager) == listing(reg), "and the same kinds and endpoints: %r" % (listing(eager),))

class AutoRegistry(endpointkit.Registry):
    def set_store(self, saved, *, on_save=None):
        self.policy = saved.get("auto", {})
        endpointkit.Registry.set_store(self, saved, on_save=on_save)

    def auto(self, kind):
        return getattr(self, "policy", {}).get(kind, True)


def boot_headset(registry):
    registry.register(Listed("audio.out", "usb-sound", [("headset", "Headset")]))
    chosen = registry.chosen("audio.out")
    if registry.auto("audio.out") and "usb-sound:headset" not in chosen:
        registry.select("audio.out", ["usb-sound:headset"] + chosen)


connections.BOARD_PROVIDERS = [("headset", boot_headset), ("speakers", speakers)]
for selection, prefs, expected in (
    (["spk:desk", "usb-sound:headset"], {}, ["spk:desk", "usb-sound:headset"]),
    (["spk:desk"], {"audio.out": False}, ["spk:desk"]),
):
    del connections._done[:]
    endpointkit.registry = AutoRegistry()
    with open(kept_path, "w") as f:
        json.dump({"selection": {"audio.out": selection}, "auto": prefs}, f)
    connections.register()
    chosen = endpointkit.registry.chosen("audio.out")
    check(chosen == expected, "boot discovery preserves the saved sound order and switch: %r" % (chosen,))

os.remove(kept_path)
if FAILS:
    print("%d checks failed" % len(FAILS))
    sys.exit(1)
print("connections start: all checks passed on", sys.implementation.name)
