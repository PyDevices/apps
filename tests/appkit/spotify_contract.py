# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""``applibs.app.services`` and the Spotify speaker service, on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/spotify_contract.py
    python tests/appkit/spotify_contract.py --plant=eager-output   # must FAIL

A stand-in ``earful`` plays the board, and a stand-in pump stream takes what
it writes. It prints one PASS/FAIL line per check and exits non-zero on any
failure. ``--plant=NAME`` breaks the speaker in one known way first (see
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

from applibs.app import data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/spotify-data"


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class Device:
    """earful's Device, as far as the service uses it."""

    def __init__(self, name, bitrate=160):
        self.name = name
        self.bitrate = bitrate
        self.volume = 0
        self.started = self.stopped = False
        self.pcm = None
        self.playing = False
        self.track = self.title = self.artist = self.album = self.art = None
        self.position = self.duration = 0
        self.pending = []
        self.serviced = 0
        EARFUL.devices.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def attach(self, pcm):
        if pcm is None:
            raise TypeError("attach needs a pcm")
        self.pcm = pcm

    def service(self):
        self.serviced += 1
        if self.playing and self.pcm.space() >= 4:
            self.pcm.write(bytes(4))

    def events(self):
        out, self.pending = tuple(self.pending), []
        return out


class Earful:
    def __init__(self):
        self.devices = []
        self.blob = None
        self.given = None

    def available(self):
        return True

    def set_credentials(self, blob):
        self.given = blob

    def has_credentials(self):
        return self.blob is not None

    def credentials(self):
        return self.blob

    Device = Device


class Stream:
    def __init__(self):
        self.written = 0
        self.closed = False
        self.ring = None
        self.queued = 0

    def write(self, buf):
        self.written += len(buf)
        return len(buf)

    def space(self):
        return 4096

    def level(self):
        return self.queued

    def deinit(self):
        self.closed = True


class Transport:
    def __init__(self):
        self.volume = None

    def set_volume(self, v):
        self.volume = v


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


EARFUL = Earful()
STREAMS = []
ONLINE = [True]


def board():
    """A fresh pretend board: earful, the services' state and the data folder."""
    global EARFUL
    services._reset()
    for f in (services.FILE, "spotify/earful.credentials", "spotify/config.json"):
        try:
            os.remove(ROOT + "/" + f)
        except OSError:
            pass
    EARFUL = Earful()
    sys.modules["earful"] = EARFUL
    STREAMS[:] = []
    ONLINE[0] = True
    app = App()
    services.boot(app)
    return app


def speaker_module():
    """applibs.media.spotify, its sound and network made the pretend board's."""
    from applibs.media import spotify as M

    def opener(fmt, device=None):
        s = Stream()
        STREAMS.append(s)
        return None, s, Transport()

    M.open_output = opener
    M._computer = lambda: False
    M._online = lambda: ONLINE[0]
    M._clock_set = lambda: True
    return M


def on():
    """The speaker turned on, and up."""
    speaker_module()
    svc = services.enable("spotify", True)
    svc._tick()
    return svc


def saved():
    try:
        with open(ROOT + "/" + services.FILE) as f:
            return json.loads(f.read())
    except OSError:
        return {}


def running_ticker(svc):
    live = [t for t in svc._timers if t.running]
    expect(len(live) == 1, "%d timers run" % len(live))
    return live[0]


# -- the checks ------------------------------------------------------------------


@check
def boot_starts_nothing_and_imports_nothing():
    board()
    expect(services.get("spotify") is None, "a service started with nothing saved")
    expect("applibs.media.spotify" not in sys.modules, "boot imported a service that's off")
    expect(saved() == {}, "boot wrote settings: %r" % saved())


@check
def it_isnt_offered_without_earful():
    board()
    del sys.modules["earful"]
    try:
        expect(not services.available("spotify"), "offered on a firmware with no earful")
        expect("spotify" not in services.known(), "Settings would show it")
    finally:
        sys.modules["earful"] = EARFUL
    expect(services.available("spotify"), "not offered with earful")
    expect(services.service_class("spotify").page == "Sound", "not on the Sound page")


@check
def on_waits_for_wifi_then_starts_the_speaker():
    board()
    speaker_module()
    ONLINE[0] = False
    svc = services.enable("spotify", True)
    svc._tick()
    expect(svc.dev is None and not EARFUL.devices, "it started before Wi-Fi")
    expect("Wi-Fi" in svc.status, "status %r" % svc.status)
    expect(saved() == {"spotify": {"on": True}}, "saved %r" % saved())
    heard = []
    svc.listen("t", lambda event, value: heard.append(event))
    ONLINE[0] = True
    svc._tick()
    dev = svc.dev
    expect(dev is not None and dev.started and dev.pcm is svc.out, "the speaker didn't come up")
    M = speaker_module()
    expect(dev.name == M.DEFAULT_NAME and dev.volume == 70, "name %r volume %r" % (dev.name, dev.volume))
    expect("ready" in heard, "listeners heard %r" % heard)


@check
def its_name_and_pairing_come_from_the_spotify_folder():
    board()
    folder = data.app_dir("spotify")
    data.makedirs(folder)
    with open(folder + "/config.json", "w") as f:
        f.write(json.dumps({"name": "Kitchen", "volume": 40}))
    with open(folder + "/earful.credentials", "wb") as f:
        f.write(b"old")
    svc = on()
    expect(svc.dev.name == "Kitchen" and svc.dev.volume == 40, "name %r volume %r" % (svc.dev.name, svc.dev.volume))
    expect(EARFUL.given == b"old", "the pairing wasn't given to earful: %r" % (EARFUL.given,))
    EARFUL.blob = b"new"
    svc._saved_at -= 2 * speaker_module().SAVE_MS
    svc._tick()
    with open(folder + "/earful.credentials", "rb") as f:
        expect(f.read() == b"new", "a new pairing wasn't kept")


@check
def the_output_opens_only_for_sound():
    board()
    svc = on()
    M = speaker_module()
    expect(STREAMS == [] and not svc.out.open, "an output opened before any sound")
    expect(running_ticker(svc).ms == M.IDLE_TICK_MS, "it ticks fast with nothing to move")
    svc.dev.playing = True
    svc._tick()
    expect(len(STREAMS) == 1 and STREAMS[0].written > 0, "sound didn't open the output")
    expect(running_ticker(svc).ms == M.PUMP_MS, "it doesn't move sound every PUMP_MS")
    expect(svc.out._transport.volume == 70, "the volume wasn't set on the output")


@check
def a_quiet_output_closes_and_opens_again():
    board()
    svc = on()
    M = speaker_module()
    svc.dev.playing = True
    svc._tick()
    expect(not services.shed(), "shed closed the output while it plays")
    svc.dev.playing = False
    svc._tick()
    import multimer

    svc._idle = multimer.ticks_add(multimer.ticks_ms(), -M.IDLE_MS)
    svc._tick()
    expect(STREAMS[0].closed and not svc.out.open, "a quiet output stayed open")
    expect(running_ticker(svc).ms == M.IDLE_TICK_MS, "it still ticks fast")
    svc.dev.playing = True
    svc._tick()
    expect(len(STREAMS) == 2 and not STREAMS[1].closed, "sound didn't open it again")


@check
def shed_closes_a_quiet_output():
    board()
    svc = on()
    svc.dev.playing = True
    svc._tick()
    svc.dev.playing = False
    expect(services.shed(), "shed freed nothing")
    expect(STREAMS[0].closed and not svc.out.open, "shed left the output open")
    expect(svc.running and not svc.dev.stopped, "shed stopped the speaker")


@check
def a_view_closing_leaves_it_playing():
    board()
    svc = on()
    heard = []
    svc.use("spotify")
    svc.listen("spotify", lambda event, value: heard.append((event, value)))
    svc.dev.pending = [("playing", True)]
    svc._tick()
    expect(("events", (("playing", True),)) in heard, "the view heard %r" % heard)
    svc.release("spotify")
    expect(svc.users == [] and svc.running and not svc.dev.stopped, "the view's close stopped the speaker")
    svc.dev.pending = [("playing", False)]
    svc._tick()
    expect(len(heard) == 1, "a released view still hears: %r" % heard)


@check
def off_withdraws_it_from_spotify():
    app = board()
    svc = on()
    dev = svc.dev
    svc.dev.playing = True
    svc._tick()
    heard = []
    svc.listen("spotify", lambda event, value: heard.append(event))
    services.enable("spotify", False)
    expect(dev.stopped, "the speaker is still in Spotify's devices")
    expect(STREAMS[0].closed, "the output stayed open")
    expect(heard == ["stopped"], "the view heard %r" % heard)
    expect(services.get("spotify") is None and saved() == {}, "saved %r" % saved())
    expect(app.timers and not [t for t in app.timers if t.running], "a timer outlived it")


@check
def a_restart_brings_it_back():
    board()
    on()
    services._reset()  # what a restart forgets; the settings file stays
    speaker_module()
    app = App()
    started = services.boot(app)
    svc = services.get("spotify")
    expect("spotify" in started and svc is not None, "started %r" % started)
    svc._tick()
    expect(svc.dev is not None and svc.dev.started, "it didn't come back up")


# -- planted faults: each must make its check fail ---------------------------------


def _plant_eager_output():
    M = speaker_module()
    first = M.Output.__init__

    def eager(self, fmt, device=None):
        first(self, fmt, device)
        self._open()

    M.Output.__init__ = eager


def _plant_view_stops():
    M = speaker_module()

    def release(self, user):
        services.Service.release(self, user)
        self.dev.stop()

    M.Speaker.release = release


def _plant_no_shed():
    M = speaker_module()
    M.Speaker.shed = lambda self: False


def _plant_eager_boot():
    import applibs.media.spotify  # noqa: F401


PLANTS = {
    "eager-output": (_plant_eager_output, "the_output_opens_only_for_sound"),
    "view-stops": (_plant_view_stops, "a_view_closing_leaves_it_playing"),
    "no-shed": (_plant_no_shed, "shed_closes_a_quiet_output"),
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
            if name != "eager-boot":
                sys.modules["earful"] = EARFUL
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
