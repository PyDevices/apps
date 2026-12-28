# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""`applibs.app.receivers`: how a board finds the screens it can cast to.

    python receivers_checks.py          # from tests/appkit, with the harness's paths

A stand-in network: an mDNS browse that hears a Roku by its model name and a
smart TV, a Roku's control port that answers with the name its owner gave
it, and a worker that runs each job at once. A receiver must be listed by
the name it was given, asked for only where `ask` allows, and the receivers
chosen before must be asked again without a sweep.

``RECEIVERS_PLANT=<name>`` breaks it one way, and the checks must then fail.
Exit status 0 when every check passes.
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
sys.path[:0] = [_join(_ROOT, "lib"), _HERE, _TESTS, _join(_OMNI, "packages", "endpointkit"), _join(_OMNI, "packages", "icons"), _LIB]

FAILS = []
COUNT = [0]


def check(cond, what):
    COUNT[0] += 1
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


# -- the network ----------------------------------------------------------------

ROKU = "192.0.2.10"
TV = "192.0.2.20"
OTHER_ROKU = "192.0.2.30"  # one the checks never let it ask
asked = []  # the hosts whose control port was asked


class Endpoints:
    added = []

    @staticmethod
    def device_info(host):
        asked.append(host)
        if host in (ROKU, OTHER_ROKU):
            return {"serial": "X" + host[-2:], "name": 'Bedroom 65" TV' if host == ROKU else "Den", "model": "TCL Roku TV - 842"}
        raise OSError(111)  # nothing on 8060

    class _Receivers:
        @staticmethod
        def add(found):
            Endpoints.added.extend(found)

    @staticmethod
    def register_receivers(registry=None, keep=None):
        return Endpoints._Receivers


class Castdisplay:
    endpoints = Endpoints


sys.modules["castdisplay"] = Castdisplay
sys.modules["castdisplay.endpoints"] = Endpoints


class _Service:
    def __init__(self, name, host):
        self.instance_name = name
        self.ipv4_address = host


browses = []


class Server:
    def __init__(self, iface):
        pass

    def find(self, service_type, protocol, timeout):
        browses.append((service_type, protocol))
        return [
            _Service("TCL Roku TV - 842", ROKU),
            _Service("TCL Roku TV - 842", ROKU),  # heard twice
            _Service("Living room", TV),
            _Service("Roku Express", OTHER_ROKU),
        ]

    def deinit(self):
        pass


class Mdns:
    pass


Mdns.Server = Server


class WLAN:
    def __init__(self, which):
        pass

    def ifconfig(self):
        return ("192.0.2.2", "255.255.255.0", "192.0.2.1", "192.0.2.1")


class Network:
    STA_IF = 0


Network.WLAN = WLAN
sys.modules["mdns"] = Mdns
sys.modules["network"] = Network
sys.modules["board_peripherals"] = type("BoardPeripherals", (), {"PERIPHERALS": {"wlan"}})


class Worker:
    """Runs each job at once, on the caller's thread."""

    cancelled = []

    def submit(self, work, done=None, key=None, owner=None, release=None):
        try:
            value, error = work(), None
        except Exception as e:  # noqa: BLE001
            value, error = None, e
        if done is not None and not getattr(owner, "closed", False):
            done(value, error)

    def cancel(self, owner):
        Worker.cancelled.append(owner)


import endpointkit  # noqa: E402
import endpointkit.fake  # noqa: E402, F401
from applibs.app import receivers, worker  # noqa: E402

_worker = Worker()
worker.shared = lambda: _worker

PLANT = os.getenv("RECEIVERS_PLANT")
if PLANT == "model_name":
    receivers.roku_name = lambda host: "TCL Roku TV - 842" if host in (ROKU, OTHER_ROKU) else None
elif PLANT == "asks_everyone":
    receivers._asked = lambda host: True
elif PLANT == "forgets_chosen":
    receivers.chosen_hosts = lambda registry=None, kind="cast.target": []
elif PLANT == "knocks_everyone":
    def _knocks_everyone(self, hosts):
        self.hosts = list(hosts)
        self.next = 0
        self.open = {}
        self.poll = receivers.select.poll()

    receivers.Knock.__init__ = _knocks_everyone
elif PLANT == "hands_on_after_close":
    receivers.Search.close = lambda self: None
elif PLANT not in (None, ""):
    print("no plant", PLANT)
    sys.exit(2)
if PLANT:
    print("PLANTED", PLANT)

receivers.ask = lambda host: host != OTHER_ROKU


# -- a Roku's name ----------------------------------------------------------------

check(receivers.roku_name(ROKU) == 'Bedroom 65" TV', "a Roku is named as its owner named it: %r" % (receivers.roku_name(ROKU),))
check(receivers.roku_name(TV) is None, "something that isn't a Roku has no Roku name")
check(receivers.name(ROKU) == {"name": 'Bedroom 65" TV', "host": ROKU, "kind": "roku"}, "name() gives the Roku's own name: %r" % (receivers.name(ROKU),))

# -- the browse -------------------------------------------------------------------

del asked[:]
got = receivers.announced()
check(browses[-1:] == [("_display", "_tcp")], "it browses for _display._tcp: %r" % (browses,))
check([(r["name"], r["host"], r["kind"]) for r in got] == [('Bedroom 65" TV', ROKU, "roku"), ("Living room", TV, "windows")],
      "the browse lists the Roku by its name, once, and the TV by its own: %r" % (got,))
check(OTHER_ROKU not in asked, "a receiver `ask` leaves out isn't asked anything: %r" % (asked,))
check(receivers.name(OTHER_ROKU) is None, "nor named")

# -- the receivers chosen before ------------------------------------------------

reg = endpointkit.Registry()
reg.register(endpointkit.fake.FakeProvider("cast.target", "castio", [(ROKU, "Roku at " + ROKU), ("rtsp", "RTSP from this board")]))
reg.register(endpointkit.fake.FakeProvider("cast.target", "tvs", [("den", "Roku: Den")]))
reg.refresh("cast.target")
reg.select("cast.target", "castio:" + ROKU)
check(receivers.chosen_hosts(reg) == [ROKU], "the chosen receiver's address: %r" % (receivers.chosen_hosts(reg),))
reg.select("cast.target", "castio:rtsp")
check(receivers.chosen_hosts(reg) == [], "a stream from the board is no address: %r" % (receivers.chosen_hosts(reg),))
reg.select("cast.target", "castio:" + ROKU)

# -- a search, as the second screen starts: the chosen one, then the browse ------

timers = []


def every(ms, cb):
    timers.append((ms, cb))
    return None


found = []
done = []
del asked[:]
s = receivers.Search(found.extend, every, hosts=receivers.chosen_hosts(reg), sweep=False, done=lambda: done.append(1))
check(asked[:1] == [ROKU], "the chosen receiver is asked first: %r" % (asked,))
check(found[:1] == [{"name": 'Bedroom 65" TV', "host": ROKU, "kind": "roku"}], "and listed by its name: %r" % (found[:1],))
check([r["host"] for r in found] == [ROKU, TV], "then the browse's, each receiver once: %r" % ([r["host"] for r in found],))
check(not timers, "no sweep: no timer: %r" % (timers,))
check(done == [1] and not s.looking, "and it says it's done: %r" % (done,))
check(OTHER_ROKU not in asked, "the search asks nothing `ask` leaves out: %r" % (asked,))

# -- the sweep: no knock on a host `ask` leaves out ------------------------------

knocked = []  # the hosts a socket was opened to


class _Sock:
    def setblocking(self, flag):
        pass

    def connect(self, addr):
        knocked.append(addr[0])

    def recv(self, n):
        raise OSError(111)

    def close(self):
        pass


class _Socket:
    socket = _Sock
    AF_INET = 2
    SOCK_DGRAM = 2

    @staticmethod
    def getaddrinfo(host, port):
        return [(2, 1, 0, "", (host, port))]


class _Poll:
    def register(self, s, mask):
        pass

    def unregister(self, s):
        pass

    def poll(self, ms):
        return []


class _Select:
    POLLOUT = 4
    poll = _Poll


real_socket, real_select = receivers.socket, receivers.select
receivers.socket, receivers.select = _Socket, _Select
k = receivers.Knock([OTHER_ROKU, TV])
k.step()
check(knocked == [TV], "the knock skips a host `ask` leaves out: %r" % (knocked,))
k.close()
del timers[:]
s3 = receivers.Search(found.extend, every, sweep=True)
check(s3._knock is not None and OTHER_ROKU not in s3._knock.hosts and "192.0.2.31" in s3._knock.hosts,
      "a sweep never lines up a host `ask` leaves out: %r" % (s3._knock and s3._knock.hosts[:40],))
s3.close()
receivers.socket, receivers.select = real_socket, real_select

# -- closed, it hands nothing on --------------------------------------------------

found2 = []
s2 = receivers.Search(found2.extend, every, sweep=False)
s2.close()
n = len(found2)
s2._deliver([{"name": "late", "host": "192.0.2.99", "kind": "windows"}])
check(len(found2) == n, "a closed search hands nothing on: %r" % (found2[n:],))

# -- found, listed under Cast to ------------------------------------------------

receivers.add(found)
check(Endpoints.added == found, "add() lists them in castdisplay's receivers")

print("%d checks, %d failed" % (COUNT[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
