# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Link modes' setup (``applibs.app.linkapps``) and their listening services
(``applibs.app.linklisten``), on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/linkapps_contract.py
    python tests/appkit/linkapps_contract.py --plant=keeps-the-port   # must FAIL

A stand-in ``medialink``, ``boarddev`` and ``audiodev`` play the network and
the speaker. It prints one PASS/FAIL line per check and exits non-zero on any
failure. ``--plant=NAME`` breaks the code in one known way first (see
``PLANTS``), and the check that guards against it must fail.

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

from applibs.app import data, linkapps, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/linkapps-data"


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class Medialink:
    """medialink, as far as the listening services use it."""

    IDLE = 0
    LISTENING = 1
    TALKING = 2

    class PeerUnreachable(Exception):
        pass

    Video = lambda self, link: None

    def __init__(self):
        self.busy = set()  # ports something else holds
        self.links = []
        self.intercoms = []
        self.finders = []
        self.advertisers = []
        self.found = []  # what a search finds

    def UDPTransport(self, port):
        if port in self.busy:
            raise OSError("EADDRINUSE")
        return {"port": port}

    def Link(self, transport, retries=0):
        link = Link(transport["port"])
        self.links.append(link)
        return link

    def Intercom(self, link, mic, speaker):
        ic = Intercom(link, speaker)
        self.intercoms.append(ic)
        return ic

    def SSDP(self):
        f = Finder(self)
        self.advertisers.append(f)
        return f

    def Network(self):
        if [f for f in self.finders if not f.closed]:
            raise OSError("mDNS already initialized")  # a board runs one
        f = Finder(self)
        self.finders.append(f)
        return f


class Link:
    def __init__(self, port):
        self.port = port
        self.queued = []
        self.connected = []
        self.alive = False
        self.floor = Medialink.IDLE
        self.closed = False

    def events(self):
        out, self.queued = self.queued, []
        return out

    def connect(self, address):
        self.connected.append(address)

    def close(self):
        self.closed = True


class Intercom:
    def __init__(self, link, speaker):
        self.link = link
        self.speaker = speaker
        self.played = []
        self.serviced = 0
        self.closed = False
        self.stats = {"played": 0, "underruns": 0}

    def play(self, pcm):
        self.played.append(pcm)

    def service(self):
        self.serviced += 1

    def close(self):
        self.closed = True


class Finder:
    def __init__(self, ml):
        self.ml = ml
        self.advertised = []
        self.closed = False

    def advertise(self, name, port):
        self.advertised.append((name, port))

    def find(self, name, timeout=1):
        return list(self.ml.found)

    def deinit(self):
        self.closed = True


class Speaker:
    def __init__(self):
        self.is_open = False

    def close(self):
        self.is_open = False


class Boarddev:
    def __init__(self):
        self.speakers = []

    def pcm_out(self, format, latency=None, device=None):
        s = Speaker()
        self.speakers.append(s)
        return s


class Audiodev:
    class AudioFormat:
        def __init__(self, rate, channels, bits):
            self.rate = rate


class Endpointkit:
    class registry:
        @staticmethod
        def selected(kind):
            return []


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


ML = Medialink()
BD = Boarddev()


def _install():
    sys.modules["medialink"] = ML
    sys.modules["boarddev"] = BD
    sys.modules["audiodev"] = Audiodev
    sys.modules["endpointkit"] = Endpointkit


def _forget(app):
    try:
        os.remove(data.join(ROOT, app, "config.json"))
    except OSError:
        pass


def board():
    """A fresh pretend board: its network, speaker, saved setups and services."""
    global ML, BD
    services._reset()
    # The board's synth stays off: it isn't what's checked here.
    with open(ROOT + "/" + services.FILE, "w") as f:
        f.write(json.dumps({"synth": {"on": False}}))
    for app in linkapps.APPS:
        _forget(app)
    ML = Medialink()
    BD = Boarddev()
    _install()
    app = App()
    services.boot(app)
    return app


def kept(app):
    try:
        with open(data.join(ROOT, app, "config.json")) as f:
            return json.loads(f.read())
    except OSError:
        return None


def tick(svc):
    """One pass of the service's timer, as the App would run it."""
    running = [t for t in svc._timers if t.running]
    expect(running, "%s has no timer running" % svc.name)
    running[-1].cb(running[-1])


# -- the setup -------------------------------------------------------------------


@check
def nothing_saved_is_the_defaults():
    board()
    setup = linkapps.config("medialink_doorbell")
    expect(setup["side"] == "door" and setup["house"] == "doorbell-house", "setup %r" % (setup,))
    expect(setup["peer_address"] is None and setup["port"] == 47820, "setup %r" % (setup,))
    expect(linkapps.config("medialink_walkie_talkie")["hotspot_password"] is None, "a blank password isn't None")


@check
def every_default_is_one_it_could_keep():
    for app in linkapps.APPS:
        for f in linkapps.fields(app):
            expect(f["kind"] in linkapps.KINDS, "%s %s: kind %r" % (app, f["key"], f["kind"]))
            try:
                linkapps.check(f["kind"], f["default"], f["extra"])
            except ValueError as exc:
                raise AssertionError("%s %s: its default fails: %s" % (app, f["key"], exc))


@check
def a_save_keeps_only_what_differs():
    board()
    linkapps.save("medialink_doorbell", {"side": "house", "house": "doorbell-house", "peer_address": "192.168.1.20",
                                         "port": "47820", "button_pin": ""})
    expect(kept("medialink_doorbell") == {"side": "house", "peer_address": "192.168.1.20"},
           "kept %r" % (kept("medialink_doorbell"),))
    setup = linkapps.config("medialink_doorbell")
    expect(setup["peer_address"] == ("192.168.1.20", 47820), "address %r" % (setup["peer_address"],))
    linkapps.save("medialink_doorbell", {"peer_address": "192.168.1.21:5000"})
    expect(linkapps.config("medialink_doorbell")["peer_address"] == ("192.168.1.21", 5000), "a port in the address")
    linkapps.save("medialink_doorbell", {"side": "door", "peer_address": ""})
    expect(kept("medialink_doorbell") == {}, "back to the defaults, it kept %r" % (kept("medialink_doorbell"),))


@check
def a_bad_value_keeps_nothing_and_says_which():
    board()
    try:
        linkapps.save("medialink_baby_monitor", {"name": "nursery", "port": "80"})
    except ValueError as exc:
        expect("Port" in str(exc), "said %r" % (str(exc),))
    else:
        raise AssertionError("port 80 was kept")
    expect(kept("medialink_baby_monitor") is None, "kept %r" % (kept("medialink_baby_monitor"),))
    for key, value in (("name", "a name with spaces"), ("side", "attic"), ("peer_address", "a b")):
        try:
            linkapps.save("medialink_baby_monitor", {key: value})
        except ValueError:
            pass
        else:
            raise AssertionError("%s %r was kept" % (key, value))
    try:
        linkapps.save("medialink_walkie_talkie", {"hotspot_password": "short"})
    except ValueError:
        pass
    else:
        raise AssertionError("a 5-letter hotspot password was kept")


# -- the listening services ------------------------------------------------------


@check
def boot_starts_nothing_and_imports_nothing():
    board()
    expect(services.get("doorbell") is None and services.get("babymonitor") is None, "one started")
    expect("applibs.app.linklisten" not in sys.modules, "boot imported a service that's off")
    expect(not ML.links, "boot opened a port")


@check
def they_need_medialink_and_a_speaker():
    board()
    sys.modules["boarddev"] = object()  # boarddev with no sound out
    try:
        expect(not services.available("doorbell"), "offered with no speaker")
    finally:
        sys.modules["boarddev"] = BD
    expect(services.available("doorbell") and services.available("babymonitor"), "not offered with both")
    expect(services.service_class("doorbell").page == "Link", "not on the Link page")


@check
def the_chime_listens_on_the_saved_port():
    board()
    linkapps.save("medialink_doorbell", {"side": "house", "house": "hall", "port": "47821"})
    svc = services.enable("doorbell", True)
    expect(svc is not None and ML.links and ML.links[-1].port == 47821, "listening on %r" % ([k.port for k in ML.links],))
    expect(ML.finders[-1].advertised == [("hall", 47821)], "advertised %r" % (ML.finders[-1].advertised,))
    expect(not BD.speakers[-1].is_open, "it holds the speaker open while it's quiet")


@check
def a_ring_chimes_with_any_app_open():
    from applibs.app import linklisten as L

    board()
    svc = services.enable("doorbell", True)
    heard = []
    svc.listen("home", lambda event, value: heard.append((event, value)))
    expect(svc.notice() is None, "the bar says someone's there before a ring")
    ML.links[-1].queued.append(b"ring")
    tick(svc)
    ic = ML.intercoms[-1]
    expect(len(ic.played) == 1 and ic.played[0] == L.chime(), "played %d sounds" % len(ic.played))
    expect(svc.rings == 1 and heard == [("ring", 1)], "rings %r, told %r" % (svc.rings, heard))
    expect(ic.serviced == 1, "the sound didn't move on the tick")
    expect(svc.notice() == ("doorbell", "Someone's at the door"), "notice %r" % (svc.notice(),))
    then = L.ticks_ms
    try:
        L.ticks_ms = lambda: then() + L.SHOW_MS + 1000
        expect(svc.notice() is None, "the bar still says someone's there long after")
    finally:
        L.ticks_ms = then


@check
def its_mode_takes_the_port_and_gives_it_back():
    board()
    svc = services.enable("doorbell", True)
    first = ML.links[-1]
    expect(svc.listening(), "on, it doesn't say it's listening")
    svc.use("link")
    expect(not first.closed and svc.paused is None, "another Link mode took its port")
    svc.use("medialink_doorbell")
    expect(first.closed and svc.link is None, "Doorbell opened and the service kept its port")
    expect(svc.paused and not [t for t in svc._timers if t.running], "paused %r, timers left running" % (svc.paused,))
    expect(not svc.listening(), "stepped aside, it still says it's listening")
    svc.release("medialink_doorbell")
    svc.release("link")
    expect(svc.link is not None and not svc.link.closed and svc.link is not first, "it didn't listen again")
    expect(svc.listening(), "back, it doesn't say it's listening")
    expect([t for t in svc._timers if t.running], "no tick after it came back")


@check
def off_gives_everything_back():
    app = board()
    services.enable("doorbell", True)
    link, ic, finder = ML.links[-1], ML.intercoms[-1], ML.finders[-1]
    services.enable("doorbell", False)
    expect(link.closed and ic.closed and finder.closed, "left open: link %r, intercom %r, finder %r"
           % (not link.closed, not ic.closed, not finder.closed))
    expect(services.get("doorbell") is None, "it counts as on")
    expect(not [t for t in app.timers if t.running], "a timer outlived it")


@check
def both_share_the_one_name_search():
    board()
    services.enable("doorbell", True)
    services.enable("babymonitor", True)
    door, baby = services.get("doorbell"), services.get("babymonitor")
    expect(baby.finder is not None and baby.finder is door.finder,
           "the listener has its own search, or none: %r" % (baby.finder,))
    services.enable("doorbell", False)
    expect(not baby.finder.closed, "the chime turning off ended the listener's search")
    services.enable("babymonitor", False)
    expect(len(ML.finders) == 1 and ML.finders[0].closed, "left open: %r" % [not f.closed for f in ML.finders])


@check
def a_busy_port_stays_off_and_says_why():
    board()
    ML.busy.add(47820)
    try:
        services.enable("doorbell", True)
    except OSError as exc:
        expect("47820" in str(exc), "said %r" % (str(exc),))
    else:
        raise AssertionError("turning it on didn't say the port was taken")
    expect(services.get("doorbell") is None, "it counts as on")
    with open(ROOT + "/" + services.FILE) as f:
        expect("doorbell" not in f.read(), "an on that failed was kept")


@check
def shed_gives_back_a_speaker_done_with():
    board()
    svc = services.enable("doorbell", True)
    BD.speakers[-1].is_open = True
    ML.links[-1].floor = Medialink.LISTENING
    expect(not svc.shed() and BD.speakers[-1].is_open, "it shut the speaker while the visitor talked")
    ML.links[-1].floor = Medialink.IDLE
    expect(svc.shed() and not BD.speakers[-1].is_open, "a finished sound kept the speaker")


@check
def the_listener_finds_the_monitor():
    board()
    linkapps.save("medialink_baby_monitor", {"side": "listener", "peer_address": "10.0.0.5"})
    svc = services.enable("babymonitor", True)
    link = ML.links[-1]
    expect(link.port == 47810 and ML.finders[-1].advertised == [], "port %r, advertised %r" % (link.port, ML.finders[-1].advertised))
    tick(svc)
    expect(link.connected == [("10.0.0.5", 47810)], "connected %r" % (link.connected,))
    link.alive = True
    tick(svc)
    expect(len(link.connected) == 1, "it kept looking once connected")
    expect(svc.notice() is None and not svc.sound(), "sound before any came")
    link.floor = Medialink.LISTENING
    expect(svc.sound() and svc.notice() == ("child_care", "Sound"), "the monitor's sound didn't show")


@check
def a_save_starts_it_again_with_the_new_port():
    board()
    svc = services.enable("babymonitor", True)
    first = ML.links[-1]
    linkapps.save("medialink_baby_monitor", {"port": "47900"})
    svc.restart()
    expect(first.closed and svc.link.port == 47900, "still on %r" % (svc.link.port,))


@check
def a_restart_brings_it_back():
    board()
    services.enable("doorbell", True)
    services._reset()  # what a restart forgets; the settings file stays
    started = services.boot(App())
    expect("doorbell" in started and services.get("doorbell").link is not None, "started %r" % (started,))


@check
def each_mode_can_listen_at_once():
    board()
    linkapps.save("medialink_video_doorbell", {"side": "inside"})
    enabled = []
    expect(set(linkapps.LISTENERS) == set(linkapps.APPS), "a mode is missing its switch")
    for app, name in linkapps.LISTENERS.items():
        expect(not services.enabled(name), "%s listened before it was switched on" % name)
        svc = services.enable(name, True)
        expect(svc.app_name == app and svc.listening(), "%s didn't start listening" % name)
        expect(svc.link.port == linkapps.defaults(app)["port"], "%s opened the wrong port" % name)
        enabled.append(svc)
    expect(len(set(svc.link.port for svc in enabled)) == len(enabled), "listeners share a default port")
    expect(len(ML.advertisers) == 4, "incoming connections can't find every advertised mode")
    for svc in enabled:
        link = svc.link
        services.enable(svc.name, False)
        expect(link.closed and not svc.running, "%s didn't stop" % svc.name)
    expect(all(f.closed for f in ML.advertisers), "stopped listeners still advertised")


# -- planted faults: each must make its check fail ---------------------------------


def _plant_address_as_text():
    linkapps.address = lambda text, port: (text or "").strip() or None


def _plant_keeps_the_port():
    from applibs.app import linklisten as L

    L._Listener.use = services.Service.use


def _plant_chime_only_in_app():
    from applibs.app import linklisten as L

    L.DoorbellChime._heard = lambda self: None


def _plant_off_leaves_it_open():
    from applibs.app import linklisten as L

    L._Listener.stop = services.Service.stop


def _plant_speaker_held():
    from applibs.app import linklisten as L

    def _open(self, first=L._Listener._open):
        first(self)
        self.intercom.speaker.is_open = True

    L._Listener._open = _open


def _plant_search_each():
    from applibs.app import linklisten as L

    L._share_finder = lambda medialink: medialink.Network()
    L._drop_finder = lambda: None


def _plant_eager_boot():
    import applibs.app.linklisten  # noqa: F401


def _plant_listening_always():
    from applibs.app import linklisten as L

    L._Listener.listening = lambda self: self.running


PLANTS = {
    "listening-always": (_plant_listening_always, "its_mode_takes_the_port_and_gives_it_back"),
    "address-as-text": (_plant_address_as_text, "a_save_keeps_only_what_differs"),
    "keeps-the-port": (_plant_keeps_the_port, "its_mode_takes_the_port_and_gives_it_back"),
    "chime-only-in-app": (_plant_chime_only_in_app, "a_ring_chimes_with_any_app_open"),
    "off-leaves-it-open": (_plant_off_leaves_it_open, "off_gives_everything_back"),
    "speaker-held": (_plant_speaker_held, "the_chime_listens_on_the_saved_port"),
    "search-each": (_plant_search_each, "both_share_the_one_name_search"),
    "eager-boot": (_plant_eager_boot, "boot_starts_nothing_and_imports_nothing"),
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
            _install()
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
