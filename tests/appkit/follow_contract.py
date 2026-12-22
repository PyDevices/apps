# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Apps that follow their kinds: `AppScope.follow`, the apps that move with a choice, and Bit World's pick.

`AppScope.follow` calls an app back when the endpoints in use for a kind
change and stops when the app closes. Then each app that plays or
connects is run against endpointkit with stand-in providers, and a choice
made while it runs has to reach it: Media Player, Synth Station and
midiEngine reopen their sound on the chosen device, Synth Station reads the
chosen MIDI inputs, Weather and Clock fetch again when the network moves,
and Bit World's script picks an output by name.

    APPKIT_DATA=/tmp/follow python tests/appkit/follow_contract.py
    micropython tests/appkit/follow_contract.py

``FOLLOW_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks
must then fail. The apps' screens need LVGL and icons (which draws with
ttfio): without them those checks are skipped, said in a line starting
SKIPPED, and the rest still run. Exits 1 if a check fails, 2 if endpointkit isn't there.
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
# lib first: tests/appkit would hide the real applibs.app. The repository's root
# holds the apps package, and Bit World's folder its modules by name.
sys.path[:0] = [_join(_ROOT, "lib"), _ROOT, _join(_ROOT, "apps", "bitworld"), _HERE, _TESTS,
                _join(_OMNI, "packages", "endpointkit"),
                _join(_OMNI, "packages", "midiports"),
                _join(_OMNI, "packages", "icons"),
                _LIB]
if sys.implementation.name != "micropython":
    sys.path.append(_join(_OMNI, "utils"))  # hostnet, and ttfio over freetype-py; a board has ttfio built in

try:
    import endpointkit
except ImportError as e:
    print("can't run the follow checks:", e)
    sys.exit(2)

try:
    import icons  # noqa: F401
    NO_ICONS = None
except ImportError as e:
    # applibs.app draws its buttons with icons, which needs ttfio. Nothing before
    # the apps' screens draws, so they run with icons stood in, and the
    # screens are skipped.
    NO_ICONS = str(e)

    class _Icons:
        lvgl = None

    sys.modules["icons"] = _Icons
    print("SKIPPED: the apps' screens, since icons won't load here:", e)

from applibs.app import connections  # noqa: E402

from endpointkit.fake import FakeProvider  # noqa: E402

import boarddev  # noqa: E402
from appdev import App  # noqa: E402
from applibs.app import scope as S  # noqa: E402
from applibs.app.scope import AppScope  # noqa: E402

PLANT = os.getenv("FOLLOW_PLANT")
#: Each breaks one thing, and must make a check fail.
PLANTS = (
    "forgets_to_unfollow",  # close() leaves the subscription behind
    "every_event",  # follow calls back on news that changes nothing in use
    "unknown_kind_raises",  # follow refuses a kind no library has added yet
    "synth_deaf",  # Synth Station's output ignores a new audio.out
    "midi_deaf",  # Synth Station keeps reading its own MIDI ports
    "synthstation_unpinned",  # Synth Station leaves midi.in unpinned, so the synth reads it too
    "weather_deaf",  # Weather and Clock don't fetch when the network moves
    "pick_ignored",  # Bit World lists the outputs but picks none
    "mediaplayer_deaf",  # Media Player ignores a new audio.out
    "board_synth_deaf",  # the synth midiEngine plays through ignores a new audio.out
    "midiengine_midi_deaf",  # midiEngine keeps reading its own MIDI ports
    "midiengine_board_deaf",  # midiEngine on a board ignores the links chosen for midi.in
    "midiengine_takes_port",  # midiEngine starts the USB host on an ESP32-S3's one port
    "multifx_deaf",  # MultiFX ignores a new audio.out
    "stompbox_deaf",  # Stompbox ignores a new audio.out
    "walkie_talkie_deaf",  # Walkie-talkie ignores a new audio.out and audio.in
    "sound_keeps_old",  # a talking app leaves the sound device it moved from open
    "baby_monitor_deaf",  # Baby monitor ignores a new audio.out and audio.in
    "doorbell_deaf",  # Doorbell ignores a new audio.out and audio.in
    "hands_free_deaf",  # Hands free ignores a new audio.out and audio.in
    "surveillance_camera_deaf",  # the surveillance camera ignores a new audio.out and audio.in
    "video_doorbell_deaf",  # the video doorbell ignores a new audio.out and audio.in
    "videophone_deaf",  # the videophone ignores a new audio.out and audio.in
    "sound_cuts_turn",  # a talking app swaps its microphone without opening the new one
    "spotify_deaf",  # the Spotify speaker ignores a new audio.out
    "spotify_leaks",  # the Spotify speaker leaves the output it moved from open
    "hostcamera_deaf",  # HostCamera ignores a new camera
    "surveillance_camera_camera_deaf",  # the surveillance camera keeps its first camera
    "video_doorbell_camera_deaf",  # the video doorbell keeps its first camera
    "videophone_camera_deaf",  # the videophone keeps its first camera
    "camera_keeps_old",  # HostCamera leaves the camera it moved from open
)

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


def ids(endpoints):
    return [ep.id for ep in endpoints]


def deaf(scope):
    """Make *scope*'s app hear nothing: its follow subscribes to nothing."""
    scope.follow = lambda kind, callback, registry=None: []


if PLANT == "forgets_to_unfollow":
    _follow = AppScope.follow

    def _forgetful(self, kind, callback, registry=None):
        now = _follow(self, kind, callback, registry)
        self._follows = []
        return now

    AppScope.follow = _forgetful
elif PLANT == "every_event":
    S._in_use = lambda endpoints: object()
elif PLANT == "unknown_kind_raises":
    _follow = AppScope.follow

    def _strict(self, kind, callback, registry=None):
        (registry if registry is not None else endpointkit.registry).selected(kind)
        return _follow(self, kind, callback, registry)

    AppScope.follow = _strict


# -- the stand-ins ---------------------------------------------------------------


class Devices(endpointkit.Provider):
    """A computer's sound devices as audiodev lists them: the device's name in caps."""

    def __init__(self, kind, name, found):
        endpointkit.Provider.__init__(self, kind, name)
        self.found = found

    def scan(self):
        return [self.endpoint(local, label, caps=caps) for local, label, caps in self.found]


class Player:
    """What a board config's ``audio_out`` returns, recording where it plays."""

    def __init__(self, fmt, kwargs):
        self.format = fmt
        self.device = kwargs.get("device")
        self.sample = None
        self.closed = False
        self.pumped = False
        self.paused = False

    def attach(self, scope):
        pass

    def detach(self):
        pass

    def set_volume(self, percent):
        pass

    def play(self, sample, loop=False):
        self.sample = sample

    def stop(self):
        self.sample = None

    def close(self):
        self.closed = True

    def service(self):
        pass


class Peripherals:
    """A ``board_peripherals`` with an ``audio_out`` role and no I2S of its own."""

    PERIPHERALS = ("audio_out",)

    def __init__(self):
        self.opened = []

    def audio_out(self, fmt=None, **kwargs):
        player = Player(fmt, kwargs)
        self.opened.append(player)
        return player


class Instrument:
    output = "the instrument's output"


bp = Peripherals()
sys.modules["board_peripherals"] = bp
# No pump and no I2S driver: every player here is the board config's audio_out.
from audiodev import pump  # noqa: E402

pump.available = lambda feature=None: False
sys.modules["_audioif"] = None

TEST_DIR = os.getenv("APPKIT_TEST_DIR") or "."


_MADE = []  # what the checks created here, removed again at the end


def _mkdir(path):
    try:
        os.mkdir(path)
        _MADE.append(path)
    except OSError:
        pass
    return path


def _touch(path):
    with open(path, "wb") as f:
        f.write(b"\x00" * 16)
    _MADE.append(path)
    return path


def _clean_up():
    for path in reversed(_MADE):
        for remove in (os.remove, os.rmdir):
            try:
                remove(path)
                break
            except OSError:
                pass


# -- AppScope.follow, on a registry of its own ----------------------------------

reg = endpointkit.Registry()
speakers = FakeProvider("audio.out", "fake", [("a", "A"), ("b", "B")])
reg.register(speakers)
app = App()
scope = AppScope(app, "follower")
heard = []
now = scope.follow("audio.out", lambda eps: heard.append(ids(eps)), registry=reg)
check(now == [], "nothing is in use before a choice: %r" % (now,))
reg.select("audio.out", "fake:a")
check(heard == [["fake:a"]], "a choice reaches the app: %r" % (heard,))
reg.select("audio.out", "fake:a")
check(len(heard) == 1, "the same choice again isn't news: %r" % (heard,))
speakers.add("c", "C")
reg.poll()
check(len(heard) == 1, "an endpoint nobody chose isn't news: %r" % (heard,))
speakers.set_state("a", endpointkit.CONNECTED)
reg.poll()
check(len(heard) == 2 and heard[-1] == ["fake:a"], "a change of state in what's in use is news: %r" % (heard,))
reg.pin("audio.out", "fake:b", "other app")
check(heard[-1] == ["fake:b"], "another app's pin moves what's in use: %r" % (heard,))
reg.unpin("other app")
check(heard[-1] == ["fake:a"], "lifting the pin moves it back: %r" % (heard,))
told = len(heard)
problems = scope.close()
check(problems == [], "close released everything: %r" % (problems,))
reg.select("audio.out", "fake:c")
check(len(heard) == told, "a closed app hears nothing: %r" % (heard[told:],))
check(not reg._subs, "close unsubscribed from the registry: %d left" % len(reg._subs))
try:
    scope.follow("audio.out", lambda eps: None, registry=reg)
    check(False, "a closed scope refuses to follow")
except RuntimeError:
    pass

# A kind no library has added yet (storage on a computer) is followed all
# the same: nothing is in use, until a library adds it and it's chosen.
late = AppScope(app, "late")
heard_late = []
try:
    now = late.follow("late.kind", lambda eps: heard_late.append(ids(eps)), registry=reg)
    check(now == [], "nothing is in use for a kind nobody added: %r" % (now,))
except ValueError as exc:
    check(False, "follow refused a kind nobody added: %r" % (exc,))
endpointkit.add_kind("late.kind", endpointkit.ONE)
reg.register(FakeProvider("late.kind", "late", [("x", "X")]))
reg.select("audio.out", "fake:b")
check(heard_late == [], "news of another kind isn't news: %r" % (heard_late,))
reg.select("late.kind", "late:x")
check(heard_late == [["late:x"]], "a choice for the kind, once added, reaches the app: %r" % (heard_late,))
check(late.close() == [] and not reg._subs, "close unsubscribed from the registry: %d left" % len(reg._subs))

# Without endpointkit nothing is ever chosen.
saved = sys.modules.pop("endpointkit")
saved_path = sys.path[:]
if sys.implementation.name == "cpython":
    sys.modules["endpointkit"] = None  # an import of it then fails, wherever it's installed
else:
    sys.path[:] = [p for p in sys.path if not p.endswith("/endpointkit")]
bare = AppScope(app, "bare")
try:
    import endpointkit as _frozen  # noqa: F401
except ImportError:
    _frozen = None
if _frozen is None:
    check(bare.follow("audio.out", lambda eps: None) == [], "without endpointkit follow returns []")
else:
    print("SKIPPED: this interpreter has endpointkit frozen in, so the check without it can't run")
bare.close()
sys.path[:] = saved_path
sys.modules["endpointkit"] = saved

# connections.device: the name a computer opens, None for a board's endpoint.
check(connections.device([]) is None, "nothing chosen is the default device")

# -- the apps, against the device's own registry ---------------------------------

R = endpointkit.registry
outs = Devices("audio.out", "host-out", [
    ("default", "System default", {"device": None}),
    ("spk", "Speakers", {"device": "Speakers"}),
    ("usb", "USB Headset", {"device": "USB Headset"}),
])
R.register(outs)


def app_scope(name):
    s = AppScope(App(), name)
    if PLANT == name + "_deaf":
        deaf(s)
    return s


# Synth Station's output: a computer's player reopens on the chosen device and
# the instrument plays on.
if PLANT == "synth_deaf":
    from apps.synthstation import audio as _synth_audio

    _synth_audio.Output._moved = lambda self, endpoints: None
from apps.synthstation.audio import Output  # noqa: E402

synth_scope = AppScope(App(), "synthstation")
out = Output(synth_scope)
inst = Instrument()
out.start(inst)
first = bp.opened[-1]
check(first.device is None and first.sample is inst.output, "Synth Station plays to the default first")
R.select("audio.out", "host-out:usb")
moved_to = bp.opened[-1]
check(moved_to is not first and moved_to.device == "USB Headset", "Synth Station reopens on the chosen device: %r" % (moved_to.device,))
check(first.closed, "Synth Station closes the output it left")
check(moved_to.sample is inst.output, "the same instrument plays on there, not restarted")
synth_scope.close()
R.select("audio.out", "host-out:spk")
check(bp.opened[-1] is moved_to, "a closed Synth Station doesn't follow")
R.select("audio.out", None)

# Synth Station's MIDI: chosen inputs are read through midiports.endpoints,
# which opened them; with none chosen it opens its own again.
import midiports  # noqa: E402
from midiports import endpoints as midi_endpoints  # noqa: E402


class Port:
    def __init__(self, name):
        self.name = name
        self.waiting = bytearray()
        self.closed = False

    def any(self):
        return len(self.waiting)

    def readinto(self, buf, nbytes=None):
        n = min(len(self.waiting), len(buf))
        if not n:
            return None
        buf[:n] = self.waiting[:n]
        self.waiting = self.waiting[n:]
        return n

    def read(self, nbytes=None):
        data, self.waiting = bytes(self.waiting), bytearray()
        return data or None

    def close(self):
        self.closed = True


class fakemidi:  # noqa: N801 - named as a backend module is: the provider's name comes from it
    """A computer's MIDI backend, where a port has one reader at a time."""

    __name__ = "fakemidi"
    held = []
    ports = {}

    @staticmethod
    def available():
        return [midiports.PortInfo(name, name, midiports.IN) for name in ("Keys", "Pads")]

    @staticmethod
    def open_port(info):
        if info.name in fakemidi.held:
            raise OSError("%s is open in another program" % info.name)
        port = fakemidi.ports[info.name] = Port(info.name)
        return port


midi_endpoints.register(R, backend=fakemidi)
from apps.synthstation import midi as synth_midi  # noqa: E402


class Notes:
    """A parser's sink, counting notes."""

    def __init__(self):
        self.on = []

    def note_on(self, note, velocity, channel):
        self.on.append(note)

    def note_off(self, note, channel):
        pass

    def control(self, controller, value, channel):
        pass

    def bend(self, value, channel):
        pass

    def program(self, number, channel):
        pass


if PLANT == "midi_deaf":
    synth_midi.Inputs._open_chosen = lambda self: False


class Held:
    """Synth Station's own inputs, holding Keys the way its open of every port does."""

    kind = "desktop"

    def any(self):
        return 0

    def close(self):
        fakemidi.held[:] = []


try:
    from apps.synthstation.station import Station
except ImportError as e:
    Station = None
    print("SKIPPED: Synth Station's MIDI move needs LVGL:", e)
if Station is not None:
    class Stub:
        shown = 0

        def _show_midi(self):
            self.shown += 1

    stub = Stub()
    stub.inputs = Held()
    fakemidi.held[:] = ["Keys"]
    midi_scope = AppScope(App(), "synthstation-midi")
    midi_scope.follow("midi.in", lambda eps: Station._midi_moved(stub, eps))
    R.select("midi.in", "fakemidi-midi-in:Keys")
    check("Keys" in fakemidi.ports, "the chosen input opens once the app lets go of it")
    inputs = stub.inputs
    check(inputs is not None and inputs.names() == ["Keys"], "Synth Station reads the chosen input: %r" % (inputs and inputs.names(),))
    if "Keys" in fakemidi.ports and inputs is not None:
        fakemidi.ports["Keys"].waiting = bytearray(b"\x90\x3c\x40")
        sink = Notes()
        inputs.poll(synth_midi.Parser(sink))
        check(sink.on == [60], "a note on the chosen input plays: %r" % (sink.on,))
    midi_scope.close()
    R.select("midi.in", None)

# Synth Station pins midi.in while it's open, so the device's synth leaves the
# inputs to it, and the pin follows an input chosen while it's open.
if PLANT == "synthstation_unpinned":
    synth_midi.Pin._keep = lambda self, event=None, kind=None: None
station_pin = synth_midi.Pin(R)
check(R.pinned("midi.in") == (synth_midi.OWNER, []), "Synth Station pins midi.in as it opens: %r" % (R.pinned("midi.in"),))
R.select("midi.in", "fakemidi-midi-in:Keys")
check(R.pinned("midi.in") == (synth_midi.OWNER, ["fakemidi-midi-in:Keys"]),
      "its pin moves to an input chosen while it's open: %r" % (R.pinned("midi.in"),))
station_pin.close()
check(R.pinned("midi.in") is None, "and closing lifts it")
R.select("midi.in", None)

# Weather and Clock: when another network connects, the forecast and the clock
# are asked for again at once.
from applibs.time import forecast, localtime  # noqa: E402

nets = FakeProvider("net", "wifi", [("Home", "Home", endpointkit.CONNECTED), ("Cafe", "Cafe", endpointkit.CONNECTED)])
R.register(nets)
R.select("net", "wifi:Home")


class Worker:
    def __init__(self):
        self.jobs = []

    def submit(self, work, done=None, key=None, release=None):
        self.jobs.append(work)


forecast.ip_place = {"name": "Here", "lat": 1.0, "lon": 2.0, "units": "C", "from_ip": True}
forecast._got_at = forecast._tried_at = forecast.time.time()  # fresh: nothing to fetch
localtime._synced_at = 1
weather_scope = app_scope("weather")
weather_scope.worker = Worker()
forecast.keep_fresh(weather_scope)
check(weather_scope.worker.jobs == [], "a fresh forecast isn't fetched")
R.select("net", "wifi:Cafe")
check(forecast.fetch in weather_scope.worker.jobs, "a new network fetches the forecast at once")
check(localtime._synced_at is None, "and sets the clock again over it")
weather_scope.close()

# Bit World's script: it lists the outputs and picks one by a word of its name.
from bit_output import pick_audio_out  # noqa: E402

if PLANT == "pick_ignored":
    boarddev.env_set("BIT_WORLD_AUDIO", "")
else:
    boarddev.env_set("BIT_WORLD_AUDIO", "headset")
R.select("audio.out", None)
device = pick_audio_out()
check(R.selection("audio.out") == ["host-out:usb"], "Bit World's pick reaches the registry: %r" % (R.selection("audio.out"),))
check(device == "USB Headset", "and its music opens there: %r" % (device,))
R.select("audio.out", None)

# A computer's camera: `connections.HostCamera` opens the chosen one and moves when the choice does.
class Cam:
    """What hostcamera's ``open_camera`` gives: records its device and whether it was let go."""

    made = []

    def __init__(self, spec):
        if spec == "Broken":
            raise OSError("that camera won't open")
        self.spec = spec
        self.closed = False
        Cam.made.append(self)

    def take(self, timeout=None):
        return b"\xff\xd8picture\xff\xd9"

    def deinit(self):
        if PLANT != "camera_keeps_old":
            self.closed = True


class FakeHostCamera:
    NoPicture = OSError

    @staticmethod
    def open_camera(spec=None, **kwargs):
        return Cam(spec)


real_hostcamera = sys.modules.get("hostcamera")
sys.modules["hostcamera"] = FakeHostCamera
cameras = Devices("camera", "host-cam", [
    ("default", "System default", {"device": None}),
    ("front", "Front camera", {"device": "Front"}),
    ("back", "Back camera", {"device": "Back"}),
    ("broken", "Broken camera", {"device": "Broken"}),
])
R.register(cameras)
R.select("camera", "host-cam:front")
told = []
camera_scope = app_scope("hostcamera")
del Cam.made[:]
watching = connections.HostCamera(camera_scope, size="QVGA", on_error=told.append)
check(len(Cam.made) == 1 and Cam.made[0].spec == "Front", "HostCamera opens the camera chosen before it started")
check(watching.take() == b"\xff\xd8picture\xff\xd9", "and gives its pictures")
first = Cam.made[-1]
R.select("camera", "host-cam:back")
check(Cam.made[-1].spec == "Back" and Cam.made[-1] is not first, "HostCamera moves to the camera chosen while it runs")
check(first.closed, "HostCamera lets go of the camera it left")
second = Cam.made[-1]
R.select("camera", "host-cam:broken")
check(len(told) == 1 and "won't open" in told[0], "a camera that won't open is told in words: %r" % (told,))
check(Cam.made[-1] is second and not second.closed, "and the working camera keeps running")
R.select("camera", "host-cam:back")
check(Cam.made[-1] is second, "choosing the camera already open opens nothing")
camera_scope.close()
check(second.closed, "closing the app lets go of its camera")
made = len(Cam.made)
R.select("camera", "host-cam:front")
check(len(Cam.made) == made, "a closed app doesn't follow the camera")
R.select("camera", None)
if real_hostcamera is None:
    del sys.modules["hostcamera"]
else:
    sys.modules["hostcamera"] = real_hostcamera
R.unregister(cameras)

# Spotify: the speaker service on a computer moves to the chosen device; earful
# keeps writing to the one output, which closes the device it left.
class SpotifyDevice:
    """earful's Device: what the service starts and hands its output to."""

    def __init__(self, name=None, bitrate=None):
        self.attached = []
        self.stopped = False
        self.playing = False
        self.track = None
        self.volume = 0
        self.written = 0

    def start(self):
        pass

    def attach(self, pcm):
        self.attached.append(pcm)

    def service(self):
        # earful's pump: write is the one method an output must have.
        for pcm in self.attached[-1:]:
            space = getattr(pcm, "space", None)
            room = 7056 if space is None else space()
            if self.playing and room >= 4:
                self.written += pcm.write(bytes(4)) or 0
            for name in ("service", "queued_size"):
                call = getattr(pcm, name, None)
                if call is not None:
                    call()

    def events(self):
        return ()

    def stop(self):
        self.stopped = True


class Earful:
    Device = SpotifyDevice

    @staticmethod
    def available():
        return True

    @staticmethod
    def has_credentials():
        return False

    @staticmethod
    def set_credentials(blob):
        pass


class Sink:
    """A computer's PCM output, recording where it plays."""

    opened = []

    def __init__(self, fmt, kwargs):
        self.device = kwargs.get("device")
        self.closed = False
        Sink.opened.append(self)

    def open(self):
        pass

    def close(self):
        self.closed = True

    def write(self, data):
        return len(data)

    def service(self):
        pass

    def queued_size(self):
        return 0


class ServiceTimer:
    running = True

    def deinit(self):
        self.running = False


class ServiceApp:
    def every(self, ms, callback):
        return ServiceTimer()

    after = every


sys.modules["earful"] = Earful
real_pcm_out = boarddev.pcm_out
boarddev.pcm_out = lambda fmt=None, **kwargs: Sink(fmt, kwargs)
from applibs.app import services  # noqa: E402
from applibs.media import spotify as spotify_service  # noqa: E402

spotify_service._computer = lambda: True
spotify_service._online = lambda: True
spotify_service._clock_set = lambda: True
if PLANT == "spotify_deaf":
    spotify_service.Speaker._follow_output = lambda self, reg: None
elif PLANT == "spotify_leaks":

    def _leaky_move(self, device):
        self.device = device
        self._open()

    spotify_service.Output.move = _leaky_move
services.boot(ServiceApp(), names=())
R.select("audio.out", "host-out:spk")
speaker = services.start("spotify")
speaker._tick()
check(speaker.dev is not None and speaker.out._host is Sink.opened[-1], "Spotify's speaker starts")
check(speaker.out.device == "Speakers", "Spotify's speaker opens the device chosen before it started: %r" % (speaker.out.device,))
speaker.dev.playing = True
speaker._tick()
check(speaker.dev.written, "Spotify plays through a computer's output, which says nothing about room")
speaker.dev.playing = False
first = speaker.out._host
R.select("audio.out", "host-out:usb")
now_out = speaker.out._host
check(now_out is not first and now_out.device == "USB Headset",
      "Spotify's speaker reopens on the chosen device: %r" % (now_out.device,))
check(speaker.dev.attached == [speaker.out], "earful keeps writing to the one output")
check(first.closed and not now_out.closed, "Spotify closes the output it left")
R.select("audio.out", None)
check(speaker.out.device is None, "the system default again: %r" % (speaker.out.device,))
sp_dev, sp_out = speaker.dev, speaker.out._host
services.stop("spotify")
check(sp_dev.stopped and sp_out.closed, "turning it off stops the speaker and its output")
n = len(Sink.opened)
R.select("audio.out", "host-out:spk")
check(len(Sink.opened) == n, "a stopped speaker doesn't follow")
R.select("audio.out", None)
boarddev.pcm_out = real_pcm_out
del sys.modules["earful"]

# -- the apps on a screen ----------------------------------------------------------

lv = None
if NO_ICONS is None:
    try:
        import _headless
        import lvgl as lv
    except ImportError as e:
        print("SKIPPED: Media Player, midiEngine and Cast need LVGL here:", e)

if lv is not None:
    W, H = 800, 480
    _headless.display(W, H)

    def screen_scope(name):
        s = app_scope(name)
        s.root = lv.obj(lv.screen_active())
        s.root.set_size(W, H)
        s.size = (W, H)
        s.rect = (0, 0, W, H)
        # Timers run when the check says: one-shots at once, the rest never.
        s.after = lambda ms, callback=None, name=None: callback(None)
        s.every = lambda ms=None, callback=None, period=None, name=None: None
        return s

    # A song opened from Files moves to the chosen device.
    class Decoder:
        sample_rate = 44100
        channel_count = 2
        bits_per_sample = 16

        def __init__(self, f):
            self.file = f

        def deinit(self):
            pass

    class MP3:
        MP3Decoder = Decoder

    music = _mkdir(_join(TEST_DIR, "music"))
    song = _join(music, "song.mp3")
    _touch(song)
    from apps import mediaplayer  # noqa: E402

    media_scope = screen_scope("mediaplayer")
    media_scope.at = song
    saved_mp3 = sys.modules.get("audiomp3")
    sys.modules["audiomp3"] = MP3
    try:
        before = len(bp.opened)
        mediaplayer.main(media_scope)
        first = bp.opened[before] if len(bp.opened) > before else None
        check(first is not None and first.device is None and isinstance(first.sample, Decoder),
              "Media Player plays to the default first")
        R.select("audio.out", "host-out:spk")
        now_out = bp.opened[before + 1] if len(bp.opened) > before + 1 else None
        check(now_out is not None and now_out.device == "Speakers",
              "Media Player reopens on the chosen device: %r" % (now_out and now_out.device,))
        check(first is not None and first.closed and first.sample is None,
              "Media Player stops and closes the output it left")
        check(now_out is not None and isinstance(now_out.sample, Decoder), "the song plays on there")
    finally:
        media_scope.close()
        R.select("audio.out", None)
        if saved_mp3 is None:
            del sys.modules["audiomp3"]
        else:
            sys.modules["audiomp3"] = saved_mp3

    # midiEngine: the device's synth, which it plays through, plays on
    # through the chosen device.
    class Part:
        inst = None
        program = 0
        bank_msb = bank_lsb = 0
        volume = 100
        pan = 64
        bend = 8192
        drums = False
        notes = 0
        last = None

    class Module:
        reverb_level = chorus_level = master_level = 100
        loaded = "the bank"
        error = None

        def __init__(self, rate, channels, bank=None, cache_bytes=None):
            self.output = "the module's output"
            self.parts = [Part() for _ in range(16)]

        def feed(self, data):
            pass

        def fill(self):
            pass

        def keep_up(self):
            pass

        def panic(self):
            pass

        def name(self, channel):
            return "Piano"

        def prepare(self):
            pass

        def set_master(self, v):
            pass

        def close(self):
            pass

    class Deferred:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class Engine:
        DEFAULT_MASTER = 100
        DEFAULT_VOLUME = 100
        DEFAULT_PAN = 64
        DEFAULT_REVERB = 40
        DEFAULT_CHORUS = 0
        BEND_CENTER = 8192
        Module = Module

        @staticmethod
        def deferred(module):
            return Deferred()

        @staticmethod
        def board_cache_bytes():
            return None

    class SoundModule:
        engine = Engine

    class Sampler:
        pass

    sys.modules["soundmodule"] = SoundModule
    sys.modules["audioinstruments"] = Sampler
    sys.modules["audioinstruments.soundfont"] = Sampler
    Sampler.soundfont = Sampler
    boarddev.env_set("SOUNDFONT", _touch(_join(TEST_DIR, "bank.sf2")))
    boarddev.env_set("MIDI_DIR", _mkdir(_join(TEST_DIR, "midi")))
    try:
        from apps import midiengine
    except ImportError as e:
        midiengine = None
        print("SKIPPED: midiEngine:", e)
    if midiengine is not None:
        from applibs.media import synth as board_synth

        if PLANT == "board_synth_deaf":
            board_synth.Synth._audio_moved = lambda self, event, kind: None
        me_scope = screen_scope("midiengine")
        midiengine.main(me_scope)
        me_synth = midiengine.state["synth"]
        me_synth.feed(b"\x90\x3c\x40")  # a key: the bank opens and the synth joins the pump
        first = me_synth.out
        check(first is not None and first.device is None, "midiEngine's synth plays to the default first: %r" % (me_synth.error,))
        R.select("audio.out", "host-out:usb")
        now_out = me_synth.out
        check(now_out is not first and now_out is not None and now_out.device == "USB Headset",
              "the synth reopens on the chosen device: %r" % (now_out and now_out.device,))
        check(now_out is not None and now_out.sample == "the module's output", "the same sound module plays on there")
        # midiEngine's MIDI: on a computer the inputs chosen for midi.in are
        # read through midiports.endpoints, once midiEngine lets go of them.
        if sys.platform in midiengine.DESKTOPS:
            if PLANT == "midiengine_midi_deaf":
                midiengine.midiin.open_chosen = lambda: None
            fakemidi.held[:] = ["Keys"]
            midiengine.state["port"] = Held()
            R.select("midi.in", "fakemidi-midi-in:Keys")
            me_port = midiengine.state["port"]
            check(midiengine.state["midi"] == "Keys", "midiEngine reads the chosen input: %r" % (midiengine.state["midi"],))
            if "Keys" in fakemidi.ports and me_port is not None:
                fakemidi.ports["Keys"].waiting = bytearray(b"\x90\x3c\x40")
                got = me_port.read() if me_port.any() else None
                check(got is not None and bytes(got) == b"\x90\x3c\x40", "a note on the chosen input reaches midiEngine: %r" % (got,))
            R.select("midi.in", None)
        me_scope.close()
        R.select("audio.out", None)
        # On a board, the board's own links chosen for midi.in (here a stand-in
        # backend) are read beside the hub, and a new choice moves it there.
        if PLANT == "midiengine_board_deaf":
            midiengine.midiin.open_chosen = lambda: None

        class Board:
            platform = "esp32"

        real_sys = midiengine.sys
        midiengine.sys = Board
        try:
            board_scope = screen_scope("midiengine-board")
            midiengine.main(board_scope)
            check(midiengine.state["chosen"] is None, "midiEngine on a board reads no link before one is chosen")
            R.select("midi.in", "fakemidi-midi-in:Pads")
            board_port = midiengine.state["chosen"]
            check(board_port is not None and midiengine.state["chosen_names"] == "Pads",
                  "midiEngine on a board reads the link chosen for midi.in: %r" % (midiengine.state["chosen_names"],))
            if "Pads" in fakemidi.ports and board_port is not None:
                fakemidi.ports["Pads"].waiting = bytearray(b"\x90\x3e\x40")
                got = board_port.read() if board_port.any() else None
                check(got is not None and bytes(got) == b"\x90\x3e\x40", "a note on the chosen link reaches midiEngine: %r" % (got,))
            R.select("midi.in", None)
            check(midiengine.state["chosen"] is None, "and it lets go when none is chosen")
            board_scope.close()

            # The hub's USB host: on an ESP32-S3 it would take the board's one
            # port from the computer and the REPL, so midiEngine joins a host
            # something else runs but never starts one; on an ESP32-P4, whose
            # host has a port of its own, it starts it.
            class Core:
                on = False
                hubs = []

                @staticmethod
                def running():
                    return Core.on

                @staticmethod
                def stats():
                    return {}

                @staticmethod
                def stop():
                    Core.on = False

            class Hub:
                devices = []

                def any(self):
                    return 0

                def close(self):
                    pass

            class UsbHost:
                @staticmethod
                def all_ports():
                    Core.on = True
                    Core.hubs.append(Hub())
                    return Core.hubs[-1], None

            class UsbPkg:
                core = Core

            class Timer:
                def deinit(self):
                    pass

            saved = {n: sys.modules.get(n) for n in ("usb", "usb.core", "midiports.usb_host")}
            real_usb_host = getattr(midiports, "usb_host", None)
            real_board, real_machine = connections._board, connections._machine
            sys.modules["usb"], sys.modules["usb.core"], sys.modules["midiports.usb_host"] = UsbPkg, Core, UsbHost
            midiports.usb_host = UsbHost
            connections._board = lambda: True
            if PLANT == "midiengine_takes_port":
                connections.USB_HOST_APART["ESP32S3"] = False

            def hub_opened(machine, running):
                """Whether midiEngine opened the hub on *machine* with the host
                *running* or not, and whether it then took the host as its own."""
                Core.on, Core.hubs = running, []
                connections._machine = lambda: machine
                scope = screen_scope("midiengine-" + machine)
                timers = []
                scope.every = lambda ms=None, callback=None, period=None, name=None: timers.append(callback) or Timer()
                midiengine.main(scope)
                for tick in list(timers):
                    if tick.__name__ == "setup":
                        tick(Timer())
                found = (bool(Core.hubs), midiengine.state["host"], midiengine.state.get("hostless"))
                scope.close()
                return found

            try:
                got = hub_opened("ESP32S3", False)
                check(got[0] is False and Core.on is False, "on an ESP32-S3 midiEngine leaves the USB host off: %r" % (got,))
                check(got[2] is True, "and knows its MIDI comes from Connections: %r" % (got,))
                got = hub_opened("ESP32S3", True)
                check(got[:2] == (True, False) and Core.on is True,
                      "on an ESP32-S3 it joins a host something else runs, and leaves it running: %r" % (got,))
                got = hub_opened("ESP32P4", False)
                check(got[:2] == (True, True), "on an ESP32-P4 it starts the host, its own to stop: %r" % (got,))
            finally:
                connections.USB_HOST_APART.pop("ESP32S3", None)
                connections._board, connections._machine = real_board, real_machine
                for name, mod in saved.items():
                    if mod is None:
                        sys.modules.pop(name, None)
                    else:
                        sys.modules[name] = mod
                if real_usb_host is None:
                    del midiports.usb_host
                else:
                    midiports.usb_host = real_usb_host
        finally:
            midiengine.sys = real_sys
            from applibs.app import services as board_services

            board_services.stop("synth")  # its timers would keep the program running

    # Link holds a microphone and a speaker in an Intercom: the
    # sound chosen in the picker is opened and swapped in while they run.
    try:
        import medialink
    except ImportError as e:
        print("SKIPPED: Link, since medialink won't import here:", e)
        medialink = None
    if medialink is not None:
        class Voice:
            """A computer's PCM input or output, recording where it opens."""

            made = []

            def __init__(self, fmt, kwargs):
                self.format = fmt
                self.device = kwargs.get("device")
                self.is_open = False
                self.closed = False
                Voice.made.append(self)

            def open(self):
                self.is_open = True

            def close(self):
                self.is_open = False
                self.closed = True

            def readinto(self, buf):
                return 0

            def try_write(self, data):
                return len(data)

            def queued_size(self):
                return 0

        real_pcm = boarddev.pcm_in, boarddev.pcm_out
        boarddev.pcm_in = lambda fmt=None, **kwargs: Voice(fmt, kwargs)
        boarddev.pcm_out = lambda fmt=None, **kwargs: Voice(fmt, kwargs)
        mics = Devices("audio.in", "host-in", [
            ("default", "System default", {"device": None}),
            ("desk", "Desk mic", {"device": "Desk mic"}),
            ("headset", "Headset mic", {"device": "Headset mic"}),
        ])
        R.register(mics)
        Intercoms = []

        real_intercom = medialink.Intercom

        class Recorded(real_intercom):
            def __init__(self, *args, **kwargs):
                real_intercom.__init__(self, *args, **kwargs)
                Intercoms.append(self)

        medialink.Intercom = Recorded
        real_finders = medialink.MDNS, medialink.Network

        def no_search(*args, **kwargs):
            raise OSError("no peer search in this check: it would announce on the real network")

        medialink.MDNS = medialink.Network = no_search
        # The apps listen on fixed ports (47800, 47810); another program on the
        # computer may hold one, so each check takes a port the system picks.
        real_udp = medialink.UDPTransport
        medialink.UDPTransport = lambda port=0, **kwargs: real_udp(0, **kwargs)
        if PLANT == "sound_keeps_old":
            _old_close = Voice.close
            Voice.close = lambda self: None
        if PLANT == "sound_cuts_turn":
            AppSound = connections.Sound
            connections.Sound._in_moved = lambda self, eps: setattr(self.intercom, "mic", self.open_mic())

        def set_up(name, settings, fn, *args):
            """Run *fn* with *name*'s Link page set to *settings* (its side, say),
            then put the page back as it was."""
            from applibs.app import linkapps

            linkapps.save(name, settings)
            try:
                fn(*args)
            finally:
                linkapps.save(name, linkapps.defaults(name))

        def talks(name, module, mic, speaker, label=None, **settings):
            """Open *module*'s app set up with *settings*, and choose another
            output and input while it runs."""
            set_up(name, settings, _talks, label or name, name, module, mic, speaker)

        def _talks(label, name, module, mic, speaker):
            del Intercoms[:]
            R.select("audio.out", "host-out:spk")
            R.select("audio.in", "host-in:desk")
            scope = screen_scope("link")
            scope.at = name[len("medialink_"):]
            if PLANT == scope.at + "_deaf":
                deaf(scope)
            scope.foreground = lambda fn, steps=True: True
            module.main(scope)
            if not Intercoms:
                check(False, "%s starts an intercom" % label)
                scope.close()
                return
            talk = Intercoms[-1]
            if speaker:
                check(talk.speaker is not None and talk.speaker.device == "Speakers",
                      "%s opens the speaker chosen before it started: %r" % (label, talk.speaker and talk.speaker.device))
                first = talk.speaker
                R.select("audio.out", "host-out:usb")
                check(talk.speaker is not first and talk.speaker.device == "USB Headset",
                      "%s plays on the output chosen while it runs: %r" % (label, talk.speaker.device))
                check(first.closed, "%s closes the speaker it left" % label)
            else:
                check(not hasattr(talk.speaker, "device"), "%s has no speaker to move" % label)
                silent = talk.speaker
                R.select("audio.out", "host-out:usb")
                check(talk.speaker is silent, "%s stays on its silent output" % label)
            if mic:
                check(talk.mic is not None and talk.mic.device == "Desk mic",
                      "%s opens the microphone chosen before it started: %r" % (label, talk.mic and talk.mic.device))
                first = talk.mic
                first.is_open = True  # mid-turn: the new one is open before the old is let go
                R.select("audio.in", "host-in:headset")
                check(talk.mic is not first and talk.mic.device == "Headset mic",
                      "%s records from the input chosen while it runs: %r" % (label, talk.mic.device))
                check(talk.mic.is_open and first.closed, "%s keeps the turn going on the new microphone" % label)
            else:
                check(talk.mic is None, "%s has no microphone to move" % label)
            scope.close()
            made = len(Voice.made)
            R.select("audio.out", "host-out:spk")
            R.select("audio.in", "host-in:desk")
            check(len(Voice.made) == made, "a closed %s doesn't follow" % label)
            R.select("audio.out", None)
            R.select("audio.in", None)

        def looks(name, module, label=None, **settings):
            """Open *module*'s app on a computer (no board_peripherals) set up with
            *settings*, and choose another camera while it runs."""
            set_up(name, settings, _looks, label or name, name, module)

        def _looks(label, name, module):
            sys.modules["hostcamera"] = FakeHostCamera
            R.register(cameras)
            R.select("camera", "host-cam:front")
            del Cam.made[:]
            scope = screen_scope("link")
            scope.at = name[len("medialink_"):]
            if PLANT == scope.at + "_deaf":
                deaf(scope)
            scope.foreground = lambda fn, steps=True: True
            if PLANT == scope.at + "_camera_deaf":
                follow = scope.follow
                scope.follow = lambda kind, callback, registry=None: [] if kind == "camera" else follow(kind, callback, registry)
            module.main(scope)
            check(len(Cam.made) == 1 and Cam.made[0].spec == "Front",
                  "%s opens the camera chosen before it started: %r" % (label, [c.spec for c in Cam.made]))
            if Cam.made:
                first = Cam.made[-1]
                R.select("camera", "host-cam:back")
                check(Cam.made[-1] is not first and Cam.made[-1].spec == "Back",
                      "%s sends from the camera chosen while it runs: %r" % (label, Cam.made[-1].spec))
                check(first.closed, "%s lets go of the camera it left" % label)
                last = Cam.made[-1]
                scope.close()
                check(last.closed, "closing %s lets go of its camera" % label)
            else:
                scope.close()
            R.select("camera", None)
            R.unregister(cameras)
            if real_hostcamera is None:
                del sys.modules["hostcamera"]
            else:
                sys.modules["hostcamera"] = real_hostcamera

        from apps import link

        pictures = _mkdir(_join(TEST_DIR, "pictures"))
        _touch(_join(pictures, "a.jpg"))

        class Config:
            display_drv = object()

        real_config = sys.modules.get("board_config")
        sys.modules["board_config"] = Config
        talks("medialink_walkie_talkie", link, True, True)
        talks("medialink_hands_free", link, True, True)
        talks("medialink_baby_monitor", link, True, False, "Baby monitor (monitor)", side="monitor")
        talks("medialink_baby_monitor", link, False, True, "Baby monitor (listener)", side="listener")
        talks("medialink_doorbell", link, True, True)
        talks("medialink_surveillance_camera", link, True, False, "Surveillance camera (camera)",
              side="camera", pictures=pictures)
        talks("medialink_surveillance_camera", link, False, True, "Surveillance camera (watcher)", side="watcher")
        talks("medialink_video_doorbell", link, True, True, "Video doorbell (door)", side="door", pictures=pictures)
        talks("medialink_video_doorbell", link, True, True, "Video doorbell (inside)", side="inside")
        talks("medialink_videophone", link, True, True, pictures=pictures)
        looks("medialink_video_doorbell", link, "Video doorbell (door)", side="door")
        looks("medialink_videophone", link, "Videophone")
        looks("medialink_surveillance_camera", link, "Surveillance camera (camera)", side="camera")
        if real_config is None:
            del sys.modules["board_config"]
        else:
            sys.modules["board_config"] = real_config
        medialink.Intercom = real_intercom
        medialink.UDPTransport = real_udp
        medialink.MDNS, medialink.Network = real_finders
        boarddev.pcm_in, boarddev.pcm_out = real_pcm
        R.unregister(mics)

# MultiFX: a computer's speaker moves to the chosen device and the engine plays on there.
try:
    from apps.multifx import app as stomp_app
except ImportError as e:
    print("SKIPPED: MultiFX's output, since it won't import here:", e)
    stomp_app = None
if stomp_app is not None:

    class Engine:
        def __init__(self):
            self.outputs = []

        def set_output(self, output):
            self.outputs.append(output)

    class Probe(stomp_app.App):
        """MultiFX's output handling, without its input, effects and screen."""

        def __init__(self, scope):
            self.speaker = None
            self.screen = None
            self.engine = Engine()
            self.said = []
            self.output = self.make_output(connections.device(scope.follow("audio.out", self._moved)))

        def status(self, text, good=False):
            self.said.append(text)

    R.select("audio.out", None)
    stomp_scope = app_scope("multifx")
    opened = len(bp.opened)
    probe = Probe(stomp_scope)
    check(len(bp.opened) == opened + 1 and bp.opened[-1].device is None, "MultiFX opens the default speaker first")
    R.select("audio.out", "host-out:usb")
    check(bp.opened[-1].device == "USB Headset", "MultiFX opens the chosen device: %r" % (bp.opened[-1].device,))
    check(probe.engine.outputs and probe.engine.outputs[-1].player is bp.opened[-1], "the engine is handed the new speaker")
    stomp_scope.close()
    R.select("audio.out", "host-out:spk")
    check(len(probe.engine.outputs) == 1, "a closed MultiFX doesn't follow")
    R.select("audio.out", None)

# Stompbox: the same, for its one effect.
try:
    from apps.stompbox import app as sb_app
except ImportError as e:
    print("SKIPPED: Stompbox's output, since it won't import here:", e)
    sb_app = None
if sb_app is not None:

    class SbEngine:
        def __init__(self):
            self.outputs = []

        def set_output(self, output):
            self.outputs.append(output)

    class SbRig:
        def __init__(self):
            self.engine = SbEngine()

    class SbProbe(sb_app.App):
        """Stompbox's output handling, without its effect and screen."""

        def __init__(self, scope):
            self.speaker = None
            self.screen = None
            self.rig = SbRig()
            self.said = []
            self.output = self.make_output(connections.device(scope.follow("audio.out", self._moved)))

        def status(self, text, good=False):
            self.said.append(text)

    R.select("audio.out", None)
    sb_scope = app_scope("stompbox")
    opened = len(bp.opened)
    sb_probe = SbProbe(sb_scope)
    check(len(bp.opened) == opened + 1 and bp.opened[-1].device is None, "Stompbox opens the default speaker first")
    R.select("audio.out", "host-out:usb")
    check(bp.opened[-1].device == "USB Headset", "Stompbox opens the chosen device: %r" % (bp.opened[-1].device,))
    check(sb_probe.engine.outputs and sb_probe.engine.outputs[-1].player is bp.opened[-1], "the engine is handed the new speaker")
    sb_scope.close()
    R.select("audio.out", "host-out:spk")
    check(len(sb_probe.engine.outputs) == 1, "a closed Stompbox doesn't follow")
    R.select("audio.out", None)

_clean_up()
if PLANT and PLANT not in PLANTS:
    print("unknown plant:", PLANT)
    sys.exit(2)
print("follow: %d checks, %d failed, on %s%s" % (checks[0], len(failures), sys.implementation.name,
                                                  " with " + PLANT if PLANT else ""))
sys.exit(1 if failures else 0)
