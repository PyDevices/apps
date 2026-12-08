# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Cast media service, on a pretend board with no video encoder.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/castmedia_contract.py
    python tests/appkit/castmedia_contract.py --plant=page-owns   # must FAIL

Stand-ins for castdisplay's DLNA renderers, its renderer and Roku finders,
its file server and a Roku's ECP port play the network, and a worker that
answers at once plays the thread. It prints one PASS/FAIL line per check and exits non-zero on any
failure. ``--plant=NAME`` breaks the service in one known way first (see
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

import os

_omni_lib = os.getenv("OMNIPYTHON_LIB")
if _omni_lib:
    sys.path.insert(0, _omni_lib.rstrip("/\\").rsplit(_sep, 1)[0] + _sep + "packages" + _sep + "endpointkit")

import endpointkit

try:
    import lvgl  # noqa: F401
except ImportError:
    # The file actions only touch LVGL to draw; registering one needs none.
    class _NoLvgl:
        pass

    sys.modules["lvgl"] = _NoLvgl

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/castmedia-data"
KIND = "cast.target"


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend network: castdisplay's renderers, finder and file server ---------

calls = []  # (location, what, args) for every renderer action


class Renderer:
    """Stands in for ``castdisplay.dlna.Renderer``: each action is recorded,
    and `states` says what a renderer reports."""

    states = {}  # location -> (state, position, duration)
    refuse = {}  # location -> the error play raises

    def __init__(self, location):
        self.location = location

    def play(self, url, title="", mime=None):
        calls.append((self.location, "play", (url, title, mime)))
        if self.location in Renderer.refuse:
            raise OSError(Renderer.refuse[self.location])
        Renderer.states[self.location] = ("TRANSITIONING", 0, 0)

    def stop(self):
        calls.append((self.location, "stop", ()))
        Renderer.states[self.location] = ("STOPPED", 0, 0)

    def pause(self):
        calls.append((self.location, "pause", ()))

    def resume(self):
        calls.append((self.location, "resume", ()))

    def state(self):
        return Renderer.states.get(self.location, ("NO_MEDIA_PRESENT", 0, 0))[0]

    def position(self):
        s = Renderer.states.get(self.location, ("", 0, 0))
        return s[1], s[2]


class Dlna:
    Renderer = Renderer

    @staticmethod
    def mime_for(url):
        return "audio/mpeg" if url.endswith(".mp3") else "video/mp4"


class Finder(endpointkit.Provider):
    """The renderers that answer: two receivers that play files."""

    def __init__(self):
        endpointkit.Provider.__init__(self, KIND, "dlna")

    def scan(self):
        return [
            self.endpoint("den", "DLNA: Den", caps={"host": "192.0.2.7", "type": "dlna", "location": "http://192.0.2.7:49152/d.xml"}),
            self.endpoint("pi", "DLNA: Pi", caps={"host": "192.0.2.8", "type": "dlna", "location": "http://192.0.2.8:49152/d.xml"}),
        ]


class Rokus(endpointkit.Provider):
    def __init__(self):
        endpointkit.Provider.__init__(self, KIND, "roku")

    def scan(self):
        return [self.endpoint("tv", "Roku: TV", caps={"host": "192.0.2.9", "type": "roku"})]


class Endpoints:
    finder = []
    rokus = []

    @staticmethod
    def register_renderers(registry=None):
        if not Endpoints.finder:
            Endpoints.finder.append((registry or endpointkit.registry).register(Finder()))
        return Endpoints.finder[0]

    @staticmethod
    def register(registry=None):
        if not Endpoints.rokus:
            Endpoints.rokus.append((registry or endpointkit.registry).register(Rokus()))
        return Endpoints.rokus[0]


ecp = []  # (host, method, path) for every ECP request


class Ecp:
    """Stands in for a Roku's ECP port: `player` is what its media player
    says, and `missing` makes it answer 404 to a URL, as a Roku without
    Play on Roku does."""

    player = "close"
    missing = False

    @staticmethod
    def request(host, method, path, timeout=8):
        ecp.append((host, method, path))
        if path.startswith("/input/15985"):
            if Ecp.missing:
                return 404, ""
            Ecp.player = "play"
            return 200, ""
        if path == "/query/media-player":
            return 200, '<player error="false" state="%s"><position>83000 ms</position><duration>214000 ms</duration></player>' % Ecp.player
        if path == "/keypress/Play":
            Ecp.player = "pause" if Ecp.player == "play" else "play"
        elif path == "/keypress/Home":
            Ecp.player = "close"
        return 200, ""


class FileServer:
    """Stands in for ``castdisplay.fileserve.FileServer``."""

    made = []

    def __init__(self, port=8091):
        self.port = port
        self.shared = {}
        self.polls = 0
        self.sent = 0
        self.closed = False
        FileServer.made.append(self)

    def share(self, path):
        key = "/%d/%s" % (len(self.shared) + 1, path.rsplit("/", 1)[-1])
        self.shared[key] = path
        return key

    def unshare(self, key=None):
        if key is None:
            self.shared = {}
        else:
            self.shared.pop(key, None)

    def url(self, key, host):
        return "http://%s:%d%s" % (host, self.port, key)

    def poll(self, _t=None):
        self.polls += 1
        if self.shared:
            self.sent += 4096

    def stats(self):
        return {"requests": 1, "sent": self.sent, "clients": 1}

    def close(self):
        self.closed = True


class Fileserve:
    FileServer = FileServer

    @staticmethod
    def own_address(toward=None):
        return "192.0.2.5"


class Castdisplay:
    dlna = Dlna
    endpoints = Endpoints
    fileserve = Fileserve


sys.modules["castdisplay"] = Castdisplay
sys.modules["castdisplay.dlna"] = Dlna
sys.modules["castdisplay.endpoints"] = Endpoints
sys.modules["castdisplay.fileserve"] = Fileserve
sys.modules.pop("castif", None)

from appkit import data, places, rokuplay, services, worker  # noqa: E402

rokuplay.request = Ecp.request


class Now:
    """A worker that answers at once, on the caller's thread."""

    def submit(self, work, done=None, key=None, owner=None, release=None):
        try:
            value, error = work(), None
        except Exception as exc:  # noqa: BLE001
            value, error = None, exc
        if done is not None and not worker._gone(owner):
            done(value, error)

    def cancel(self, owner):
        pass


worker.shared = lambda: Now()
held = []
places.hold = lambda owner, write=False, on_remount=None: held.append(owner)
places.release = lambda owner: held.remove(owner) if owner in held else None


class Timer:
    def __init__(self, ms, cb):
        self.ms, self.cb = ms, cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    """What the service's timers run on: `run` fires those of one period."""

    def __init__(self):
        self.timers = []

    def every(self, ms, cb):
        t = Timer(ms, cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        return self.every(ms, cb)

    def run(self, ms, times=1):
        for _ in range(times):
            for t in list(self.timers):
                if t.running and t.ms == ms:
                    t.cb(t)


def fresh():
    """A new registry with the renderers and a Roku, the service off."""
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)  # what the last check turned on
    except OSError:
        pass
    del calls[:]
    del held[:]
    Renderer.states.clear()
    Renderer.refuse.clear()
    del Endpoints.finder[:]
    del Endpoints.rokus[:]
    del FileServer.made[:]
    del ecp[:]
    Ecp.player = "close"
    Ecp.missing = False
    reg = endpointkit.Registry()
    endpointkit.registry = reg
    Endpoints.register(reg)  # the Shell's connections list Rokus already
    app = App()
    services.boot(app)
    return reg, app


def on():
    media = services.enable("castmedia")
    heard = []
    media.listen("checks", lambda event, value: heard.append((event, value)))
    return media, heard


def playing(reg, app, path="/videos/clip.mp4"):
    reg.refresh(KIND)
    reg.select(KIND, "dlna:den")
    media = services.get("castmedia")
    media.play(path)
    Renderer.states["http://192.0.2.7:49152/d.xml"] = ("PLAYING", 5, 300)
    app.run(2000)
    return media


# -- the checks ----------------------------------------------------------------------


@check
def only_without_an_encoder():
    fresh()
    expect("castmedia" in services.known(), "a board without castif can cast media")
    sys.modules["castif"] = Castdisplay  # an ESP32-P4: the second screen is its way
    try:
        expect("castmedia" not in services.known(), "a board with castif casts its screen instead")
    finally:
        sys.modules.pop("castif", None)


@check
def off_until_on_then_lists_receivers():
    reg, app = fresh()
    expect(services.get("castmedia") is None, "off until it's turned on")
    expect(len(reg.providers(KIND)) == 1, "nothing lists DLNA renderers while it's off")
    media, heard = on()
    expect(Endpoints.finder and Endpoints.finder[0] in reg.providers(KIND), "on, it lists DLNA renderers under Cast to")
    expect(media.target is None and media.status == "Choose a receiver under Cast to", "and says what to do: %r" % (media.status,))
    try:
        media.play("/videos/clip.mp4")
    except ValueError:
        pass
    else:
        raise AssertionError("play with no receiver chosen raises")


@check
def follows_cast_to():
    reg, app = fresh()
    media, heard = on()
    reg.refresh(KIND)
    reg.select(KIND, "roku:tv")
    expect(media.target is not None and media.target.id == "roku:tv", "a Roku found on the network is one it plays on")
    reg.select(KIND, "dlna:den")
    expect(media.target is not None and media.target.id == "dlna:den", "the DLNA receiver chosen is the one it plays on")
    expect(("target", media.target) in heard, "and it says so")


@check
def plays_a_file_by_url():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    play = [c for c in calls if c[1] == "play"]
    expect(play, "the receiver was asked to play")
    url, title, mime = play[-1][2]
    expect(url == "http://192.0.2.5:8091/1/clip.mp4", "at this device's address: %r" % (url,))
    expect(title == "clip" and mime == "video/mp4", "titled by the file, typed by it: %r %r" % (title, mime))
    expect(FileServer.made and "/1/clip.mp4" in FileServer.made[-1].shared, "the file is shared")
    n = media.now()
    expect(n["state"] == "PLAYING" and n["position"] == 5 and n["duration"] == 300, "it reads how far it's got: %r" % (n,))
    expect([h for h in heard if h[0] == "now"], "and tells its listeners")


@check
def keeps_playing_when_the_page_goes():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    media.use("cast")
    media.listen("cast", lambda event, value: None)
    media.release("cast")  # the Cast to card closed, or the browser tab did
    before = FileServer.made[-1].sent
    app.run(20, 10)
    expect(media.path == "/videos/clip.mp4", "what plays belongs to the service, not the app")
    expect(FileServer.made[-1].sent > before, "and the file is still served: %d -> %d" % (before, FileServer.made[-1].sent))
    expect(not [c for c in calls if c[1] == "stop"], "nobody told the receiver to stop")


@check
def ends_when_the_receiver_does():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    server = FileServer.made[-1]
    Renderer.states["http://192.0.2.7:49152/d.xml"] = ("STOPPED", 0, 0)
    app.run(2000)
    expect(media.path is None, "the film ended: nothing plays")
    expect(server.closed and not server.shared, "and the file isn't served any more")
    expect(media.target is not None, "the receiver stays chosen for the next one")


@check
def moves_to_a_new_receiver():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    reg.select(KIND, "dlna:pi")
    stops = [c for c in calls if c[1] == "stop"]
    plays = [c for c in calls if c[1] == "play"]
    expect(stops and stops[-1][0] == "http://192.0.2.7:49152/d.xml", "the old receiver stops")
    expect(plays[-1][0] == "http://192.0.2.8:49152/d.xml" and plays[-1][2][0].endswith("/1/clip.mp4"), "and the new one plays it")


@check
def stop_keeps_the_receiver():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    media.stop_playing()
    expect([c for c in calls if c[1] == "stop"], "Stop stops the receiver")
    expect(media.path is None and FileServer.made[-1].closed, "and serving")
    expect(media.target is not None, "and the receiver stays chosen")


@check
def a_refusal_is_said():
    reg, app = fresh()
    media, heard = on()
    reg.refresh(KIND)
    reg.select(KIND, "dlna:den")
    Renderer.refuse["http://192.0.2.7:49152/d.xml"] = "714 Illegal MIME-type"
    media.play("/videos/clip.mkv")
    expect(media.path is None, "nothing plays")
    expect("714" in media.status, "and it says why: %r" % (media.status,))
    expect(FileServer.made[-1].closed, "and nothing is served")


@check
def holds_the_card_while_it_reads_it():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app, "/sd/videos/clip.mp4")
    expect(held == [media], "the card stays mounted while a file on it plays")
    media.stop_playing()
    expect(held == [], "and is let go after")


@check
def off_stops_everything():
    reg, app = fresh()
    media, heard = on()
    media = playing(reg, app)
    finder = Endpoints.finder[0]
    services.enable("castmedia", False)
    expect([c for c in calls if c[1] == "stop"], "turning it off stops the receiver")
    expect(FileServer.made[-1].closed, "and serving")
    expect(finder not in reg.providers(KIND), "and the renderers it listed go")
    expect(not [t for t in app.timers if t.running], "and its timers end")


@check
def plays_on_a_roku_over_ecp():
    reg, app = fresh()
    media, heard = on()
    reg.refresh(KIND)
    reg.select(KIND, "roku:tv")
    media.play("/music/Blue Monday.mp3")
    opened = [e for e in ecp if e[2].startswith("/input/15985?")]
    expect(opened and opened[-1][0] == "192.0.2.9" and opened[-1][1] == "POST", "the Roku's media player is opened: %r" % (ecp,))
    path = opened[-1][2]
    expect("t=a&u=http%3A%2F%2F192.0.2.5%3A8091%2F1%2FBlue%20Monday.mp3&" in path, "as a song, at this device's address: %r" % (path,))
    expect("songName=Blue%20Monday" in path and "songFormat=mp3" in path, "titled and typed by the file: %r" % (path,))
    app.run(2000)
    n = media.now()
    expect(n["state"] == "PLAYING" and n["position"] == 83 and n["duration"] == 214, "it reads the player back: %r" % (n,))
    media.pause()
    expect(ecp[-1][2] == "/keypress/Play" and Ecp.player == "pause", "pause presses Play while it plays: %r" % (ecp[-2:],))
    media.pause()
    expect(ecp[-1][2] == "/query/media-player", "and not again while it's paused: %r" % (ecp[-2:],))
    media.resume()
    expect(ecp[-1][2] == "/keypress/Play" and Ecp.player == "play", "resume presses it again")
    media.stop_playing()
    expect(ecp[-1][2] == "/keypress/Home" and media.path is None, "stop closes the player")
    expect(not [e for e in ecp if e[0] != "192.0.2.9"], "and nothing else was asked")


@check
def a_roku_without_play_on_roku_is_said():
    reg, app = fresh()
    media, heard = on()
    reg.refresh(KIND)
    reg.select(KIND, "roku:tv")
    Ecp.missing = True
    media.play("/videos/clip.mp4")
    expect(media.path is None, "nothing plays")
    expect("Play on Roku" in media.status, "and it says what the Roku needs: %r" % (media.status,))
    expect(FileServer.made[-1].closed, "and nothing is served")


@check
def offers_cast_to_while_on():
    from appkit import fileactions

    fresh()
    expect("Cast to" not in fileactions.offered(), "off, no app offers Cast to")
    on()
    expect("Cast to" in fileactions.offered(), "on, an app holding a file offers Cast to")
    takes = [p for p in ("/videos/clip.mp4", "/music/Song.MP3", "/photos/IMG_0001.jpg", "/notes.txt") if [a for a in fileactions.actions(p) if a[0] == "Cast to"]]
    expect(takes == ["/videos/clip.mp4", "/music/Song.MP3", "/photos/IMG_0001.jpg"], "for a video, a song or a photo: %r" % (takes,))
    services.enable("castmedia", False)
    expect("Cast to" not in fileactions.offered(), "turned off, it's offered no more")


# -- planted faults: each must make its check fail -----------------------------------


def _plant_page_owns():
    from appkit import castmedia

    def release(self, user):
        services.Service.release(self, user)
        self.stop_playing()

    castmedia.CastMedia.release = release


def _plant_never_ends():
    from appkit import castmedia

    castmedia.DONE = ()


def _plant_finder_left():
    from appkit import castmedia

    castmedia.CastMedia._ours = property(lambda self: [], lambda self, v: None)


def _plant_with_castif():
    from appkit import castmedia

    castmedia.CastMedia.available = classmethod(lambda cls: True)


def _plant_old_receiver():
    from appkit import castmedia

    def follow(self):
        if self.target is None:
            chosen = [ep for ep in endpointkit.registry.selected(KIND) if self.plays_on(ep)]
            self.target = chosen[0] if chosen else None

    castmedia.CastMedia._follow = follow


def _plant_never_offers():
    from appkit import castmedia

    castmedia._offer = lambda on: None


def _plant_offer_left():
    from appkit import castmedia

    offer = castmedia._offer
    castmedia._offer = lambda on: offer(True)


def _plant_dlna_only():
    from appkit import castmedia

    castmedia.CastMedia.plays_on = staticmethod(lambda ep: ep.caps.get("type") == "dlna")


def _plant_no_channel_note():
    from appkit import rokuplay

    def play(self, url, title="", mime=None):
        raise OSError("the Roku answered 404")

    rokuplay.Player.play = play


PLANTS = {
    "dlna-only": (_plant_dlna_only, "plays_on_a_roku_over_ecp"),
    "no-channel-note": (_plant_no_channel_note, "a_roku_without_play_on_roku_is_said"),
    "never-offers": (_plant_never_offers, "offers_cast_to_while_on"),
    "offer-left": (_plant_offer_left, "offers_cast_to_while_on"),
    "page-owns": (_plant_page_owns, "keeps_playing_when_the_page_goes"),
    "never-ends": (_plant_never_ends, "ends_when_the_receiver_does"),
    "finder-left": (_plant_finder_left, "off_stops_everything"),
    "with-castif": (_plant_with_castif, "only_without_an_encoder"),
    "old-receiver": (_plant_old_receiver, "moves_to_a_new_receiver"),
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
