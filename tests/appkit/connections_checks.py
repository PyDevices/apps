# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""`applibs.app.connections`: which providers a device registers.

    python connections_checks.py          # from tests/appkit, with the harness's paths

Once as a computer, which gets hostnet, then as a board with Wi-Fi, which
gets wifinet and the sound outputs its firmware can drive: a stand-in
``network`` module with a station on "Home" and "Cafe" in range, a stand-in
castdisplay it must leave alone, and stand-in ``board_peripherals``,
``usb`` and ``btclassic`` modules. The board is an ESP32-P4, so its USB host
port is started; other chips check that only the P4, the S31 and the GIGA
start it. Then a board whose firmware has none of those, which must register
them without a word. Last a browser page, which gets Web MIDI's ports. Exit status 0 when every
check passes.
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
# lib first: tests/appkit would hide the real applibs.app. utils holds hostnet.
sys.path[:0] = [_join(_ROOT, "lib"), _HERE, _TESTS,
                _join(_OMNI, "packages", "endpointkit"),
                _join(_OMNI, "packages", "icons"),
                _LIB, _join(_OMNI, "utils")]

FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


import endpointkit  # noqa: E402
from applibs.app import connections  # noqa: E402

PLANT = os.getenv("CONNECTIONS_PLANT")
if PLANT == "no_wifi":
    connections._wifi = lambda: False
elif PLANT == "board_finds_rokus":
    connections.BOARD_PROVIDERS = (("castdisplay", connections._castdisplay),)
elif PLANT == "board_without_camera":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "cameraio")
elif PLANT == "board_without_cast_targets":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "castio")
elif PLANT == "no_host_camera":
    connections.HOST_PROVIDERS = tuple(p for p in connections.HOST_PROVIDERS if p[0] != "hostcamera")
elif PLANT == "headless_silent":
    connections._speakers_elsewhere = lambda: False
elif PLANT == "board_skips_audio":
    connections.BOARD_PROVIDERS = ()
elif PLANT == "starts_usb_host":
    # Starts the host port wherever there is one, the REPL's port or not.
    def _always_starts():
        import usb.core

        return {"full_speed": False} if usb.core.stats() is not None else None
    connections._usb_host_start = _always_starts
elif PLANT == "never_starts_usb_host":
    def _never_starts():
        import usb.core

        return {} if usb.core.stats() is not None else None
    connections._usb_host_start = _never_starts
elif PLANT == "board_without_midi":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "midiports")
elif PLANT == "board_without_lora":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "loraradio")
elif PLANT == "no_host_medialink":
    connections.HOST_PROVIDERS = tuple(p for p in connections.HOST_PROVIDERS if p[0] != "medialink")
elif PLANT == "medialink_without_wifi":
    connections._wifi = lambda: True
elif PLANT == "board_without_serial":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "serial")
elif PLANT == "sink_needs_source":
    _bt = connections._bt_audio

    def _source_only(registry):
        import btclassic

        if not hasattr(btclassic, "AudioSource"):
            return False
        return _bt(registry)
    connections.BOARD_PROVIDERS = tuple((n, _source_only if n == "btclassic" else add)
                                        for n, add in connections.BOARD_PROVIDERS)
elif PLANT == "phone_gets_nothing":
    connections.ANDROID_PROVIDERS = ()
elif PLANT == "browser_gets_nothing":
    connections.WEB_PROVIDERS = ()
elif PLANT == "browser_without_audio":
    connections.WEB_PROVIDERS = tuple(p for p in connections.WEB_PROVIDERS if p[0] != "audiodev")
elif PLANT == "browser_without_gamepads":
    connections.WEB_PROVIDERS = tuple(p for p in connections.WEB_PROVIDERS if p[0] != "displaydev")
elif PLANT == "browser_without_serial":
    connections.WEB_PROVIDERS = tuple(p for p in connections.WEB_PROVIDERS if p[0] != "webserial")
elif PLANT == "page_forgets":
    connections.remember_in_page = lambda registry, storage=None: True
elif PLANT == "data_forgets":
    connections.remember_in_data = lambda registry, path=None: True
    connections._remember_at_boot = lambda registry: True
elif PLANT == "ticks_forgotten":
    _state = connections._saved_state

    def _without_ticks(registry, kept, kinds, **options):
        state = _state(registry, kept, kinds, **options)
        state.pop("enabled")
        return state

    connections._saved_state = _without_ticks
elif PLANT == "no_device_roles":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS
                                        if p[0] not in ("storage", "usb.device", "btdevice"))
elif PLANT == "net_kept":
    connections.NOT_KEPT = ()
elif PLANT == "keeps_ignored":
    # Back to remember alone: a provider keeps all of its endpoints or none.
    def _remember_only(registry, endpoint_id):
        for p in registry.providers():
            if endpoint_id.startswith(p.name + ":"):
                return getattr(p, "remember", True)
        return True
    connections._kept = _remember_only
elif PLANT == "unnamed_tabs":
    connections.name_page = lambda name_of: None
elif PLANT == "host_without_renderers":
    def _rokus_only(registry):
        from castdisplay import endpoints

        endpoints.register(registry)
    connections.HOST_PROVIDERS = tuple((n, _rokus_only if n == "castdisplay" else add)
                                       for n, add in connections.HOST_PROVIDERS)
elif PLANT == "noisy_absence":
    def _usb_raises(registry):
        import usb.core

        if usb.core.stats() is None:
            raise OSError("this firmware has no USB host")
        return True
    connections.BOARD_PROVIDERS = tuple((n, _usb_raises if n == "usb.host" else add)
                                        for n, add in connections.BOARD_PROVIDERS)


def ids(reg):
    return [ep.id for ep in reg.endpoints("net")]


class Lora:
    """loraradio, which lists a radio only where the board config has one."""

    has_radio = True
    registered = []

    @staticmethod
    def register(registry=None, peripherals=None):
        if not Lora.has_radio:
            raise OSError("this board config has no LoRa radio")
        Lora.registered.append(registry)


class EspNow:
    def active(self, on):
        pass

    def add_peer(self, mac):
        pass

    def recv(self, timeout):
        return None, None

    def send(self, mac, data, sync):
        pass


class EspNowModule:
    ESPNow = EspNow


class OpenThread:
    @staticmethod
    def start():
        pass

    @staticmethod
    def role():
        return "disabled"

    @staticmethod
    def dataset():
        return None

    @staticmethod
    def discover():
        pass

    @staticmethod
    def discovered():
        return []


class MedialinkEndpoints:
    """medialink.endpoints, counting its registrations."""

    registered = []

    @staticmethod
    def register(registry=None, **kw):
        MedialinkEndpoints.registered.append(registry)


class Medialink:
    endpoints = MedialinkEndpoints


class OscEndpoints:
    """hmilink.endpoints: the OSC port, counting its registrations and the devices served."""

    registered = []
    served = []

    @staticmethod
    def register(registry=None, port=8000):
        OscEndpoints.registered.append(registry)

    @staticmethod
    def serve(device):
        OscEndpoints.served.append(device)

        def stop():
            OscEndpoints.served.remove(device)
        return stop


class _Hmilink:
    endpoints = OscEndpoints




def provider(name, fake):
    """Stand *fake* in for ``endpointkit.providers.<name>``; return what was there."""
    import endpointkit.providers as providers

    key = "endpointkit.providers." + name
    was = sys.modules.get(key)
    if fake is None:
        sys.modules.pop(key, None)
        if hasattr(providers, name):
            delattr(providers, name)
    else:
        sys.modules[key] = fake
        setattr(providers, name, fake)
    return was


provider("lora", Lora)
sys.modules["medialink"] = Medialink
sys.modules["medialink.endpoints"] = MedialinkEndpoints
sys.modules["hmilink"] = _Hmilink
sys.modules["hmilink.endpoints"] = OscEndpoints


# A computer: the operating system's link, reported.
class Cameras:
    """hostcamera, with a camera to list and no ffmpeg to run."""

    subprocess = object()
    registered = []

    @staticmethod
    def register(registry):
        Cameras.registered.append(registry)
        registry.register(endpointkit.fake.FakeProvider("camera", "host-camera", [("cam", "Desk camera")]))


import endpointkit.fake  # noqa: E402

class HostCast:
    """castdisplay's providers on a computer: the Rokus and the DLNA renderers."""

    registered = []

    @staticmethod
    def register(registry=None):
        HostCast.registered.append("rokus")

    @staticmethod
    def register_renderers(registry=None):
        HostCast.registered.append("dlna")
        registry.register(endpointkit.fake.FakeProvider("cast.target", "dlna", [("tv", "DLNA: Den TV")]))


class HostCastdisplay:
    endpoints = HostCast


sys.modules["hostcamera"] = Cameras
_castdisplay_before = sys.modules.get("castdisplay")
sys.modules["castdisplay"] = HostCastdisplay
reg = endpointkit.Registry()
names = connections.register(reg)
check("hostcamera" in names and Cameras.registered == [reg], "a computer registers hostcamera: %r" % (names,))
check([ep.id for ep in reg.endpoints("camera")] == ["host-camera:cam"], "its cameras are listed under camera")
check("castdisplay" in names and HostCast.registered == ["rokus", "dlna"], "a computer looks for Rokus and DLNA renderers: %r" % HostCast.registered)
check([ep.id for ep in reg.endpoints("cast.target")] == ["dlna:tv"], "the renderers are listed under cast.target")
del sys.modules["hostcamera"]
if _castdisplay_before is None:
    del sys.modules["castdisplay"]
else:
    sys.modules["castdisplay"] = _castdisplay_before
host_names = [name for name, _ in connections.HOST_PROVIDERS]
check(names[:1] == ["hostnet"], "a computer registers hostnet first: %r" % (names,))
check(all(name in host_names for name in names), "and only a computer's own libraries: %r" % (names,))
check("medialink" in names and MedialinkEndpoints.registered == [reg] and not Lora.registered,
      "and the medialink peers it can reach, but no LoRa radio: %r" % (names,))
check(ids(reg) and ids(reg)[0] == "host-net:default", "the host's link is listed: %r" % ids(reg))
check(connections.register(reg) is names and len(reg.providers("net")) == 1, "registering again does nothing")
check("osc" in names and OscEndpoints.registered == [reg], "a computer lists OSC: %r" % (names,))


class _Scope:
    def __init__(self):
        self.closing = []

    def on_close(self, fn):
        self.closing.append(fn)


_scope = _Scope()
_device = object()
check(connections.control(_scope, _device) is True and OscEndpoints.served == [_device],
      "an app's device is handed to OSC: %r" % OscEndpoints.served)
for _fn in _scope.closing:
    _fn()
check(OscEndpoints.served == [], "and taken back when the app closes")


class WLAN:
    """A station on Home, with Cafe in range too."""

    def __init__(self, which):
        self.which = which

    def active(self, on=None):
        return True

    def isconnected(self):
        return True

    def ifconfig(self, cfg=None):
        return ("10.0.0.9", "255.255.255.0", "10.0.0.1", "10.0.0.1")

    def config(self, key):
        return {"ssid": "Home", "mac": b"\x00\x11\x22\x33\x44\x55"}[key]

    def scan(self):
        return [(b"Home", b"", 1, -50, 3, False), (b"Cafe", b"", 6, -70, 3, False)]


class Network:
    STA_IF = 0
    AP_IF = 1
    WLAN = WLAN

    @staticmethod
    def hostname(name=None):
        return "board"


class Rokus:
    """castdisplay's provider, counting its registrations."""

    registered = []

    @staticmethod
    def register(registry=None):
        Rokus.registered.append(registry)


class Castdisplay:
    endpoints = Rokus


class Factory:
    """A board's audio_out: a factory role, called with a format."""

    capability = None

    def __call__(self, format=None, **kwargs):
        return ("codec", format)


class BoardPeripherals:
    PERIPHERALS = frozenset({"audio_out", "wlan"})
    FACTORY_ROLES = frozenset({"audio_out"})
    audio_out = Factory()


class UsbCore:
    host = True
    started = []

    @staticmethod
    def stats():
        return {"running": bool(UsbCore.started)} if UsbCore.host else None

    @staticmethod
    def running():
        return bool(UsbCore.started)

    @staticmethod
    def start(full_speed=False, classes=None):
        UsbCore.started.append(full_speed)


class UsbEndpoints:
    """usbdev.host.endpoints: register starts the port unless told not to, as the real one does."""

    registered = []

    @staticmethod
    def register(registry=None, start=True, full_speed=False):
        UsbEndpoints.registered.append(registry)
        if start:
            UsbCore.start(full_speed=full_speed)


class UsbHost:
    endpoints = UsbEndpoints


class Usb:
    core = UsbCore
    host = UsbHost


class Usbdev:
    host = UsbHost


class BoardMidi:
    """midiports.endpoints and midiports.onboard on a board: its MIDI links, registered once."""

    found = ["usb-device", "ble-device"]
    registered = []

    @staticmethod
    def links():
        return list(BoardMidi.found)

    @staticmethod
    def register(registry=None):
        BoardMidi.registered.append(registry)


class BoardMidiports:
    endpoints = BoardMidi
    onboard = BoardMidi


class Btclassic:
    """btclassic with its A2DP source and sink and its serial port;
    registering must not touch the radio."""

    class Bluetooth:
        def __init__(self):
            raise AssertionError("registering turned the Bluetooth radio on")

    class AudioSource:
        pass

    class AudioSink:
        pass

    class Serial:
        pass


heard = []
connections.print = lambda *a: heard.append(" ".join(str(x) for x in a))

# A board with Wi-Fi: its networks, joined from the picker, its sound
# outputs, and no looking for Rokus, though castdisplay is there: Cast does
# that when it opens.
sys.modules["network"] = Network
sys.modules["espnow"] = EspNowModule
sys.modules["openthread"] = OpenThread
sys.modules["castdisplay"] = Castdisplay
sys.modules["board_peripherals"] = BoardPeripherals
sys.modules["usb"] = Usb
sys.modules["usb.core"] = UsbCore
sys.modules["usb.host"] = UsbHost
sys.modules["usbdev"] = Usbdev
sys.modules["usbdev.host"] = UsbHost
sys.modules["usbdev.host.endpoints"] = UsbEndpoints
sys.modules["btclassic"] = Btclassic
sys.modules["midiports"] = BoardMidiports
sys.modules["midiports.endpoints"] = BoardMidi
sys.modules["midiports.onboard"] = BoardMidi
# An ESP32-P4, whose host port is apart from the REPL's.
connections._board = lambda: True
connections._machine = lambda: "ESP32P4"
del connections._done[:]
del connections._usb[:]
reg = endpointkit.Registry()
names = connections.register(reg)
board_names = [name for name, _ in connections.BOARD_PROVIDERS]
check(names[:1] == ["wifinet"], "a board with Wi-Fi registers wifinet: %r" % (names,))
check(all(name in board_names for name in names[1:]), "and nothing of a computer's: %r" % (names,))
check(names[1:] == ["audiodev", "usb.host", "btclassic", "midiports", "serial", "loraradio",
                    "espnowpeers", "threadnet", "medialink", "osc", "assistants"],
      "and every sound output, MIDI link, serial port, radio, medialink peer list, OSC and assistant server its firmware has: %r" % (names,))
check(reg.providers("espnow.peer") and reg.providers("thread.net"),
      "the board offers ESP-NOW peers and Thread networks")
check(Lora.registered == [reg] and MedialinkEndpoints.registered[-1] is reg, "the LoRa radio and the medialink peers are registered")
check(BoardMidi.registered == [reg], "the board's MIDI links are registered: %r" % BoardMidi.registered)
check([ep.id for ep in reg.endpoints("audio.in")] == ["bt-in:sink"],
      "the board as a Bluetooth speaker is listed under audio.in: %r" % [ep.id for ep in reg.endpoints("audio.in")])
check([ep.id for ep in reg.endpoints("serial")] == ["bt-serial:port"],
      "its Bluetooth serial port is listed under serial, and no UART its config doesn't name: %r"
      % [ep.id for ep in reg.endpoints("serial")])
check(UsbEndpoints.registered == [reg], "the USB host port's devices are registered")
check(UsbCore.started == [False], "and on an ESP32-P4 the port is started, at high speed: %r" % UsbCore.started)
check(connections.usb_host() is True and UsbEndpoints.registered == [reg] and UsbCore.started == [False],
      "the Shell asking again registers nothing more and starts nothing")
audio = [ep.id for ep in reg.endpoints("audio.out")]
check(audio == ["board-out:main"], "the board's own output is listed, and no speaker before a scan: %r" % audio)
from audiodev import endpoints as _audio_endpoints  # noqa: E402

from applibs.app import volume as _volume  # noqa: E402

check(isinstance(BoardPeripherals.audio_out, _volume._Master)
      and isinstance(BoardPeripherals.audio_out.inner, _audio_endpoints.RoutedAudioOut),
      "the board's audio_out now follows the audio.out choice, at the device's volume")
check(not heard, "nothing is printed: %r" % heard)
check("castdisplay" not in names and not Rokus.registered, "a board doesn't look for Rokus: %r" % (names,))
check(reg.selection("net") == ["wifi:Home"], "the network the board is on is chosen: %r" % reg.selection("net"))
reg.poll()
check(ids(reg) == ["wifi:Home"], "a poll lists the network the board is on and doesn't scan: %r" % ids(reg))
reg.refresh("net")  # the picker's Scan button
for _ in range(300):  # on MicroPython the scan runs on a thread of its own
    reg.poll()
    if len(ids(reg)) > 1:
        break
    __import__("time").sleep(0.01)
check(ids(reg) == ["wifi:Home", "wifi:Cafe"], "the networks in range are listed after a scan: %r" % ids(reg))
check(reg.find("wifi:Cafe").state == endpointkit.NEEDS_PAIRING, "a new secured network asks for its password")
check(not reg.providers("net") or all(p.name != "host-net" for p in reg.providers("net")), "a board doesn't report a host link")

# Where the port is started: only on a chip whose host has a controller
# of its own. Elsewhere it's registered only once a program has started it.


def usb_host_on(machine, board=True, running=False):
    UsbCore.started[:] = [True] if running else []
    UsbEndpoints.registered[:] = []
    del connections._usb[:]
    connections._board = lambda: board
    connections._machine = lambda: machine
    ok = connections.usb_host(endpointkit.Registry())
    return ok, UsbCore.started[1:] if running else list(UsbCore.started), len(UsbEndpoints.registered)


check(usb_host_on("ESP32S31") == (True, [False], 1), "an ESP32-S31: started at high speed")
check(usb_host_on("STM32H747") == (True, [True], 1), "the GIGA: started at full speed, all its port does")
check(usb_host_on("ESP32S3") == (False, [], 0), "an ESP32-S3, whose host would take the REPL's port: not started")
check(usb_host_on("ESP32S2") == (False, [], 0), "an ESP32-S2: the same")
check(usb_host_on("ESP32S3", running=True) == (True, [], 1), "unless a program started it: registered, not restarted")
check(usb_host_on("ESP32P4", board=False) == (False, [], 0), "a computer: not started, not registered")
UsbCore.started[:] = []
connections._board = lambda: True
connections._machine = lambda: "ESP32P4"

# A board whose firmware has a USB stack but no host port, btclassic
# without the A2DP source, and an audio_out that isn't a factory role: it
# registers none of them, and says nothing about it.
# A btclassic with only the sink still lists it.
del Btclassic.AudioSource
del Btclassic.Serial
del connections._done[:]
del connections._usb[:]
_audio_endpoints._routes[:] = []
from endpointkit.providers import boardserial  # noqa: E402
from audiodev import bt_audio  # noqa: E402

bt_audio._registered[:] = []
boardserial._providers[:] = []
reg = endpointkit.Registry()
names = connections.register(reg)
check("btclassic" in names and "serial" not in names and [ep.id for ep in reg.endpoints("audio.in")] == ["bt-in:sink"],
      "a btclassic with only the A2DP sink lists it, and no serial port: %r" % (names,))
UsbCore.started[:] = []
bt_audio._registered[:] = []

UsbCore.host = False
del Btclassic.AudioSink
BoardMidi.found = []
BoardMidi.registered[:] = []
del sys.modules["espnow"], sys.modules["openthread"]
Lora.has_radio = False
Lora.registered[:] = []
BoardPeripherals.FACTORY_ROLES = frozenset()
BoardPeripherals.audio_out = ("an object, not a factory",)
UsbEndpoints.registered[:] = []
del heard[:]
del connections._done[:]
del connections._usb[:]
_audio_endpoints._routes[:] = []
reg = endpointkit.Registry()
names = connections.register(reg)
check(names == ["wifinet", "medialink", "osc", "assistants"],
      "a board without them registers wifinet, the medialink peers, OSC and its assistant servers alone: %r" % (names,))
check(not reg.providers("espnow.peer") and not reg.providers("thread.net"),
      "without espnow or openthread, neither kind appears in the picker")
check(not Lora.registered, "a board config with no LoRa radio lists none, and says nothing: %r" % Lora.registered)
check(not UsbEndpoints.registered and not UsbCore.started and not reg.endpoints("audio.out"),
      "no USB host started, no sound output listed")
check(not BoardMidi.registered, "no MIDI link, no midiports")
check(not heard, "and nothing is printed: %r" % heard)

# A headless board, with no audio of its own: with Bluetooth's A2DP source
# its audio_out plays on the speaker chosen under Audio out, and nothing of
# the board's is listed; without it, it gets no audio_out at all.
if hasattr(_audio_endpoints, "NOWHERE"):  # an audiodev that routes such a board

    class _Headless:
        PERIPHERALS = frozenset({"wlan"})
        FACTORY_ROLES = frozenset()

    def _headless_register():
        sys.modules["board_peripherals"] = board = type("Headless", (_Headless,), {})
        del connections._done[:]
        del connections._usb[:]
        _audio_endpoints._routes[:] = []
        bt_audio._registered[:] = []
        reg = endpointkit.Registry()
        return board, reg, connections.register(reg)

    Btclassic.AudioSource = type("AudioSource", (), {})
    board, reg, names = _headless_register()
    routed = getattr(getattr(board, "audio_out", None), "inner", None)
    check("audiodev" in names and isinstance(routed, _audio_endpoints.RoutedAudioOut),
          "a headless board with Bluetooth gets an audio_out that plays where Audio out is chosen: %r" % (names,))
    check(not [ep.id for ep in reg.endpoints("audio.out") if ep.id.startswith("board-out")],
          "and no output of its own is listed: %r" % [ep.id for ep in reg.endpoints("audio.out")])
    del Btclassic.AudioSource
    board, reg, names = _headless_register()
    check("audiodev" not in names and getattr(board, "audio_out", None) is None,
          "one with nowhere to play gets no audio_out: %r" % (names,))
    check(not heard, "and nothing is printed: %r" % heard)
    sys.modules["board_peripherals"] = BoardPeripherals

# A board whose screen is drawn in memory gets the browser mirror, with the
# Shell's keys; one without such a screen, or a castdisplay from before the
# mirror, gets nothing and says nothing.
class _Panel:
    def __init__(self, frames):
        self.frames = frames

    def framebuffers(self):
        return self.frames


class _BoardConfig:
    display_drv = _Panel(None)


mirrors = []
Rokus.register_mirror = staticmethod(lambda registry=None, **kw: mirrors.append((registry, kw)))
sys.modules["board_config"] = _BoardConfig
for frames, want in ((None, []), ([bytearray(4)], ["mirror"])):
    _BoardConfig.display_drv = _Panel(frames)
    del mirrors[:]
    del heard[:]
    del connections._done[:]
    del connections._usb[:]
    reg = endpointkit.Registry()
    got = [n for n in connections.register(reg) if n == "mirror"]
    check(got == want, "the mirror with frames %r: %r" % (frames, got))
    check(len(mirrors) == len(want), "registered %d times: %r" % (len(want), mirrors))
    check(not heard, "and nothing is printed: %r" % heard)
from applibs.app import keys  # noqa: E402

check(mirrors and mirrors[0][0] is reg and mirrors[0][1].get("push_key") is keys.push,
      "the mirror types into the Shell's keys: %r" % (mirrors,))
del Rokus.register_mirror
del connections._done[:]
del connections._usb[:]
check("mirror" not in connections.register(endpointkit.Registry()), "an older castdisplay has no mirror")
del sys.modules["board_config"]

# An ESP32-P4 with its own camera and castio: the camera is listed under
# camera, and what castio sends to under cast.target, with no remembered
# receivers: each one listed is one that answered. A board without the camera role, or a cameraio that
# isn't for this chip, lists no camera; a castdisplay from before castio's
# targets lists none; each says nothing.


class Cameraif:
    ok = True

    @staticmethod
    def available():
        return Cameraif.ok


class Castif:
    class Cast:
        pass

    class Rtsp:
        pass


receivers = []


def _register_receivers(registry=None, keep=None):
    receivers.append(keep)
    registry.register(endpointkit.fake.FakeProvider("cast.target", "castio", [("rtsp", "RTSP from this board")]))


def p4_names(camera=True, chip=True, targets=True):
    Cameraif.ok = chip
    if camera:
        BoardPeripherals.camera = staticmethod(lambda **kw: "the camera")
    elif hasattr(BoardPeripherals, "camera"):
        del BoardPeripherals.camera
    if targets:
        Rokus.register_receivers = staticmethod(_register_receivers)
    elif hasattr(Rokus, "register_receivers"):
        del Rokus.register_receivers
    del receivers[:]
    del heard[:]
    del connections._done[:]
    del connections._usb[:]
    r = endpointkit.Registry()
    got = [n for n in connections.register(r) if n in ("cameraio", "castio")]
    return got, r


sys.modules["cameraio"] = Cameraif
sys.modules["castio"] = Castif
got, r = p4_names()
check(got == ["cameraio", "castio"], "a P4 with a camera and castio registers both: %r" % (got,))
check([(ep.id, ep.label, ep.caps.get("type")) for ep in r.endpoints("camera")] == [("board-camera:csi", "Board camera", "csi")],
      "the board's camera is listed under camera: %r" % ([ep.id for ep in r.endpoints("camera")],))
check([ep.id for ep in r.endpoints("cast.target")] == ["castio:rtsp"], "castio's targets under cast.target")
check(receivers == [None], "with nothing kept from before: %r" % (receivers,))
check(not heard, "and nothing is printed: %r" % heard)
got, r = p4_names(camera=False)
check(got == ["castio"] and not r.endpoints("camera"), "no camera role, no camera: %r" % (got,))
got, r = p4_names(chip=False)
check(got == ["castio"], "a cameraio that isn't for this chip, no camera: %r" % (got,))
got, r = p4_names(targets=False)
check(got == ["cameraio"] and not heard, "an older castdisplay, no cast targets: %r" % (got,))
del sys.modules["cameraio"]
del sys.modules["castio"]
got, r = p4_names()
check(got == [] and not heard, "a firmware without cameraio or castio registers neither: %r" % (got,))
if hasattr(BoardPeripherals, "camera"):
    del BoardPeripherals.camera
if hasattr(Rokus, "register_receivers"):
    del Rokus.register_receivers
# A board's places under Storage, what it can be to a connected USB host, and
# its Bluetooth keyboard, mouse and gamepad: each registers on a board that
# has it, without touching the radio, and a firmware that can't be a USB
# device registers nothing and says nothing.
class UsbDeviceEndpoints:
    registered = []
    refuse = False

    @staticmethod
    def register(registry=None):
        if UsbDeviceEndpoints.refuse:
            raise OSError("this firmware can't be a USB device")
        UsbDeviceEndpoints.registered.append(registry)
        return ["a provider"]


class UsbDevice:
    endpoints = UsbDeviceEndpoints


class _Hid:
    KEYBOARD = MOUSE = GAMEPAD = b""


Usb.device = UsbDevice
sys.modules["usb.device"] = UsbDevice
Usbdev.device = UsbDevice
sys.modules["usbdev.device"] = UsbDevice
sys.modules["usbdev.device.endpoints"] = UsbDeviceEndpoints
Btclassic.HIDDevice = _Hid
from applibs.app import places as _places  # noqa: E402

_host = _places.host
_places.host = lambda platform=None: "board"
del heard[:]
del connections._done[:]
del connections._usb[:]
reg = endpointkit.Registry()
names = connections.register(reg)
for name in ("storage", "usb.device", "btdevice"):
    check(name in names, "a board registers %s: %r" % (name, names))
check("btnet" not in names, "Bluetooth tethering only on a Pico W: %r" % (names,))
check("storage" in endpointkit.KINDS and [e.id for e in reg.endpoints("storage")][:1] == ["place:flash"],
      "flash is listed under Storage")
check(UsbDeviceEndpoints.registered == [reg], "the USB device roles are registered in the device's registry")
check("keys.out" in endpointkit.KINDS and [e.id for e in reg.endpoints("keys.out")] == ["bt-device-keys-out:0"],
      "the board's Bluetooth keyboard is listed")
check(not heard, "and nothing is printed: %r" % heard)
UsbDeviceEndpoints.refuse = True
del connections._done[:]
del connections._usb[:]
names = connections.register(endpointkit.Registry())
check("usb.device" not in names and not heard, "firmware that can't be a USB device: left out without a word")

# CircuitPython sets its USB up in boot.py, so it registers usbdev.device.cpusb
# in place of the roles that start a USB device while running.
class _UsbCpusb:
    registered = []

    @staticmethod
    def register(registry=None):
        _UsbCpusb.registered.append(registry)
        return ["a provider"]


class _CircuitPythonSys:
    platform = "esp32"
    modules = sys.modules

    class implementation:
        name = "circuitpython"


UsbDeviceEndpoints.refuse = False
UsbDeviceEndpoints.registered.clear()
UsbDevice.cpusb = _UsbCpusb
sys.modules["usbdev.device.cpusb"] = _UsbCpusb
connections_sys = connections.sys
connections.sys = _CircuitPythonSys
del connections._done[:]
del connections._usb[:]
reg = endpointkit.Registry()
names = connections.register(reg)
connections.sys = connections_sys
check("usb.device" in names and _UsbCpusb.registered == [reg] and not UsbDeviceEndpoints.registered,
      "CircuitPython registers cpusb, not the running USB device roles: %r" % (names,))
del UsbDevice.cpusb, sys.modules["usbdev.device.cpusb"]
_places.host = _host
del Usb.device, Usbdev.device, Btclassic.HIDDevice
del sys.modules["usb.device"], sys.modules["usbdev.device"], sys.modules["usbdev.device.endpoints"]
del connections._done[:]
del connections._usb[:]

# A browser page: its speakers and microphones through audiodev, Web MIDI's
# ports through midiports, and no Wi-Fi.
class _Browser:
    platform = "webassembly"
    implementation = sys.implementation
    modules = sys.modules


class _WebMidi:
    registered = []

    @staticmethod
    def register(registry=None):
        _WebMidi.registered.append(registry)


class _Tabs:
    name_of = None


class _Midiports:
    endpoints = _WebMidi
    tabs = _Tabs


class _PageAudio:
    registered = []

    @staticmethod
    def register(registry=None):
        _PageAudio.registered.append(registry)


class _PageInput:
    registered = []

    @staticmethod
    def register(registry=None):
        _PageInput.registered.append(registry)


class _PageSerial:
    registered = []

    @staticmethod
    def register(registry=None):
        _PageSerial.registered.append(registry)


real_serial = provider("webserial", _PageSerial)
real_input = sys.modules.get("displaydev.endpoints")
sys.modules["displaydev.endpoints"] = _PageInput
import displaydev  # noqa: E402

real_input_attr = getattr(displaydev, "endpoints", None)
displaydev.endpoints = _PageInput
real_audio = sys.modules.get("audiodev.endpoints")
sys.modules["audiodev.endpoints"] = _PageAudio
import audiodev  # noqa: E402

real_audio_attr = getattr(audiodev, "endpoints", None)
audiodev.endpoints = _PageAudio
sys.modules["midiports"] = _Midiports
sys.modules["midiports.endpoints"] = _WebMidi
sys.modules["midiports.tabs"] = _Tabs
real_sys, real_wifi = connections.sys, connections._wifi
connections.sys = _Browser
connections._wifi = lambda: False
del connections._done[:]
reg = endpointkit.Registry()
names = connections.register(reg)
check("midiports" in names, "a browser registers Web MIDI's ports: %r" % (names,))
check(_WebMidi.registered == [reg], "in the registry it was given: %r" % (_WebMidi.registered,))
check("audiodev" in names and _PageAudio.registered == [reg], "and the page's speakers and microphones: %r" % (names,))
check("displaydev" in names and _PageInput.registered == [reg], "and the gamepads the browser shows it: %r" % (names,))
check("webserial" in names and _PageSerial.registered == [reg], "and the serial ports the person lets it use: %r" % (names,))
check("usb.host" not in names and "btclassic" not in names, "and none of a board's: %r" % (names,))


# A phone: no Wi-Fi station either, but its own list, not a board's.
class _Android(_Browser):
    platform = "android"


for fake in (_WebMidi, _PageAudio, _PageInput, _PageSerial):
    del fake.registered[:]
connections.sys = _Android
del connections._done[:]
reg = endpointkit.Registry()
names = connections.register(reg)
check("audiodev" in names and _PageAudio.registered == [reg], "a phone registers its sound routes: %r" % (names,))
check("midiports" in names and _WebMidi.registered == [reg], "and its MIDI ports: %r" % (names,))
check("displaydev" in names and _PageInput.registered == [reg], "and its keyboards and gamepads: %r" % (names,))
check(not {"usb.host", "btclassic", "hostnet", "webserial"} & set(names), "and none of a board's, computer's or page's: %r" % (names,))
connections.sys = _Browser
_title = lambda: "Synth Station"  # noqa: E731
connections.name_page(_title)
check(_Tabs.name_of is _title, "the other tabs hear this one's name")
connections.sys, connections._wifi = real_sys, real_wifi
connections.name_page(lambda: "elsewhere")
check(_Tabs.name_of is _title, "away from a browser, nothing is named")
del sys.modules["midiports"]
del sys.modules["midiports.endpoints"]
del sys.modules["midiports.tabs"]
del sys.modules["midiports.onboard"]
provider("webserial", real_serial)
if real_input is not None:
    sys.modules["displaydev.endpoints"] = real_input
else:
    del sys.modules["displaydev.endpoints"]
if real_input_attr is not None:
    displaydev.endpoints = real_input_attr
else:
    del displaydev.endpoints
if real_audio is not None:
    sys.modules["audiodev.endpoints"] = real_audio
else:
    del sys.modules["audiodev.endpoints"]
if real_audio_attr is not None:
    audiodev.endpoints = real_audio_attr
else:
    del audiodev.endpoints

# A browser page keeps its choices across the restart each app from Home
# brings, in the page's storage.
from endpointkit.fake import FakeProvider  # noqa: E402


class _Storage:
    def __init__(self):
        self.items = {}

    def getItem(self, key):
        return self.items.get(key)

    def setItem(self, key, value):
        self.items[key] = value


store = _Storage()
first = endpointkit.Registry()
first.register(FakeProvider("camera", "page-camera", [("usb", "USB Camera")]))
check(connections.remember_in_page(first, store), "the page keeps choices")
first.select("camera", "page-camera:usb")
check(connections.PAGE_KEY in store.items, "a choice is kept: %r" % (store.items,))
again = endpointkit.Registry()
again.register(FakeProvider("camera", "page-camera", [("usb", "USB Camera")]))
connections.remember_in_page(again, store)
check(again.chosen("camera") == ["page-camera:usb"], "and comes back when the page starts again: %r" % (again.chosen("camera"),))
again.select("camera", None)
third = endpointkit.Registry()
connections.remember_in_page(third, store)
check(third.chosen("camera") == [], "letting it go is kept too: %r" % (third.chosen("camera"),))
check(not connections.remember_in_page(endpointkit.Registry()) or sys.platform in connections.BROWSERS, "away from a page there's no storage")

# The device's choices in the data root, for a board or a computer.
import json  # noqa: E402
import os  # noqa: E402

kept_path = _join(os.getenv("APPKIT_TEST_DIR") or os.getenv("TMPDIR") or "/tmp", "appkit-connections-check.json")
d1 = endpointkit.Registry()
d1.register(FakeProvider("camera", "cam", [("usb", "USB Camera")]))
d1.register(FakeProvider("net", "wifi", [("home", "home")]))
check(connections.remember_in_data(d1, kept_path), "the data root keeps choices")
d1.select("camera", "cam:usb")
d1.select("net", "wifi:home")
with open(kept_path) as f:
    on_disk = json.load(f)
check(on_disk.get("selection", {}).get("camera") == ["cam:usb"], "a choice is written: %r" % (on_disk,))
check("net" not in on_disk.get("selection", {}), "the network isn't: %r" % (on_disk,))
d2 = endpointkit.Registry()
connections.remember_in_data(d2, kept_path)   # before its providers are found
d2.register(FakeProvider("camera", "cam", [("usb", "USB Camera")]))
check(d2.chosen("camera") == ["cam:usb"], "and is back after a restart, found or not yet: %r" % (d2.chosen("camera"),))
with open(kept_path, "w") as f:
    json.dump({"net": ["wifi:home"]}, f)
d3 = endpointkit.Registry()
connections.remember_in_data(d3, kept_path)
check(d3.chosen("net") == [], "a kept network choice is ignored: %r" % (d3.chosen("net"),))


class _SomeKept(endpointkit.fake.FakeProvider):
    # Keeps only its "drive", like the board's USB storage role (under a kind
    # every endpointkit has).
    remember = False

    def keeps(self, local_id):
        return local_id == "drive"


class _NoneKept(endpointkit.fake.FakeProvider):
    remember = False


d4 = endpointkit.Registry()
d4.register(_SomeKept("camera", "usbdev", [("drive", "SD card, as a drive"), ("files", "Files")]))
d4.register(_NoneKept("gamepad", "usbkeys", [("kbd", "Keyboard")]))
connections.remember_in_data(d4, kept_path)
d4.select("camera", "usbdev:drive")
d4.select("gamepad", "usbkeys:kbd")
with open(kept_path) as f:
    on_disk = json.load(f)
check(on_disk.get("selection", {}).get("camera") == ["usbdev:drive"], "a provider keeps the endpoint it says it keeps: %r" % (on_disk,))
check("gamepad" not in on_disk.get("selection", {}), "and one that keeps nothing isn't kept: %r" % (on_disk,))
d5 = endpointkit.Registry()
connections.remember_in_data(d5, kept_path)
d5.register(_SomeKept("camera", "usbdev", [("drive", "SD card, as a drive"), ("files", "Files")]))
check(d5.chosen("camera") == ["usbdev:drive"], "the drive is back after a restart: %r" % (d5.chosen("camera"),))
d5.select("camera", "usbdev:files")
with open(kept_path) as f:
    on_disk = json.load(f)
check("camera" not in on_disk.get("selection", {}), "an endpoint it doesn't keep isn't: %r" % (on_disk,))
store2 = _Storage()
p1 = endpointkit.Registry()
p1.register(_SomeKept("camera", "usbdev", [("drive", "SD card, as a drive"), ("files", "Files")]))
connections.remember_in_page(p1, store2)
p1.select("camera", "usbdev:drive")
on_page = json.loads(store2.items.get(connections.PAGE_KEY, "{}"))
check(on_page.get("selection", {}).get("camera") == ["usbdev:drive"],
      "a page keeps it the same way: %r" % (store2.items,))


def _read_file(path):
    with open(path) as f:
        return f.read()


def _write_file(path, raw):
    with open(path, "w") as f:
        f.write(raw)



class _BootHeadset(FakeProvider):
    transport = "usb"
    role = endpointkit.USE

    def scan(self):
        return [self.endpoint("peer", "KM-K4", device="usb:km-k4")]


for saved in (["board:out"], ["usb-audio-out:peer", "board:out"], []):
    for timing in ("before", "during"):
        _write_file(kept_path, json.dumps({"selection": {"audio.out": saved}}))
        boot = endpointkit.Registry()
        headset = _BootHeadset("audio.out", "usb-audio-out", [])
        events = []
        boot.subscribe("audio.out", lambda event, kind: events.append(event))

        def _arrive_while_reading(*args):
            connections.open = open
            boot.register(headset)
            return open(*args)

        try:
            if timing == "before":
                boot.register(headset)
                events[:] = []
            else:
                connections.open = _arrive_while_reading
            connections.remember_in_data(boot, kept_path)
        finally:
            connections.open = open
        check(boot.chosen("audio.out") == saved, "%s: boot restores %r over a USB arrival" % (timing, saved))
        check(boot.last_auto("audio.out") is None and endpointkit.AUTO not in events,
              "%s: the restored choice has no automatic switch to Undo" % timing)
        check(boot.enabled("audio.out") == saved, "%s: boot keeps the saved ticks" % timing)
        if timing == "during" and "usb-audio-out:peer" not in saved:
            check(not headset.log, "the read finishes before any unwanted route starts")
        kept = json.loads(_read_file(kept_path))["selection"]
        check(kept.get("audio.out") == saved, "%s: restore keeps the audio choice on disk" % timing)


boot.select("audio.out", [])
check(json.loads(_read_file(kept_path))["selection"].get("audio.out") == [],
      "choosing no audio output is saved explicitly")


# A resource conflict clears the outgoing route without choosing silence.
_write_file(kept_path, "{}")
conflict = endpointkit.Registry()
conflict.register(FakeProvider("audio.out", "speaker", [("jack", "Speaker")], resources=("codec",)))
conflict.register(FakeProvider("audio.in", "microphone", [("jack", "Mic")], resources=("codec",)))
connections.remember_in_data(conflict, kept_path)
conflict.select("audio.out", "speaker:jack")
conflict.select("audio.in", "microphone:jack", confirm=True)
check(conflict.chosen("audio.out") == [], "the microphone takes the speaker's codec")
check("audio.out" not in json.loads(_read_file(kept_path))["selection"],
      "the conflict does not save an explicit empty output")
restart = endpointkit.Registry()
connections.remember_in_data(restart, kept_path)
restart.register(_BootHeadset("audio.out", "usb-audio-out"))
check(restart.chosen("audio.out") == ["usb-audio-out:peer"],
      "a headset plugged in at boot can replace the output cleared by a conflict")


class _Keyboard(FakeProvider):
    transport = "bt"
    role = endpointkit.USE

    def scan(self):
        return [self.endpoint("desk", "Desk keyboard", device="bt:desk")]


desk = "bt:desk"
for remember, read, replace in (
    (lambda reg: connections.remember_in_data(reg, kept_path),
     lambda: _read_file(kept_path), lambda raw: _write_file(kept_path, raw)),
    (lambda reg: connections.remember_in_page(reg, store),
     lambda: store.getItem(connections.PAGE_KEY), lambda raw: store.setItem(connections.PAGE_KEY, raw)),
):
    replace("{}")
    source = endpointkit.Registry()
    source.register(_Keyboard("keys", "keyboard", resources=("radio",)))
    remember(source)
    source.enable(desk, "Keyboard", endpointkit.USE)
    source.set_device_setting("usb:local", "keep_on_start", True)
    raw = " " + read()
    persisted = json.loads(raw)
    check(persisted.get("_device_rows") == {desk: ["Desk keyboard", ["keyboard:desk"], "bt"]},
          "a tick keeps the device label, endpoint id and transport")
    check(persisted.get("enabled", {}).get("keys") == ["keyboard:desk"], "a tick keeps its endpoint id")
    replace(raw)

    absent = endpointkit.Registry()
    absent.select("keys", "keys:other")
    remember(absent)
    devices = absent.devices("bt", include_saved=True)
    check(absent.enabled("keys") == ["keys:other", "keyboard:desk"], "an absent device keeps its tick")
    check(absent.chosen("keys") == ["keys:other"], "an existing choice keeps its place")
    check(len(devices) == 1 and devices[0].name == "Desk keyboard" and devices[0].state == endpointkit.UNAVAILABLE,
          "an absent saved device is listed as Unavailable")
    device = absent.find_device(desk, include_saved=True)
    check(device is not None and device.id == desk and device.state == endpointkit.UNAVAILABLE,
          "an absent saved device has its own entry")
    check(absent.device_setting("usb:local", "keep_on_start") is True, "USB startup settings survive")
    check(read() == raw, "importing saved choices leaves storage alone")

    absent.forget(desk)
    check(absent.enabled("keys") == ["keys:other"], "forgetting an absent device drops only its own tick")
    check(absent.find_device(desk, include_saved=True) is None, "forgetting an absent device drops its row")
    replace(raw)

    conflict = endpointkit.Registry()
    conflict.register(_Keyboard("keys", "keyboard", resources=("radio",)))
    conflict.register(FakeProvider("audio.out", "speaker", [("main", "Speaker")], resources=("radio",)))
    conflict.select("audio.out", "speaker:main")
    remember(conflict)
    check(conflict.chosen("keys") == [] and conflict.enabled("keys") == ["keyboard:desk"],
          "a conflicting choice is skipped while its tick stays enabled")
    check(conflict.chosen("audio.out") == ["speaker:main"] and read() == raw,
          "a rejected choice leaves the active endpoint and storage alone")

    source.enable(desk, "Keyboard", endpointkit.USE, False)
    check(desk not in json.loads(read()).get("_device_rows", {}), "unticking the last service drops an unnamed device")
    after_untick = endpointkit.Registry()
    remember(after_untick)
    check(after_untick.find_device(desk, include_saved=True) is None,
          "an unticked device without a name or settings is gone after restart")

    replace(raw)
    untick = endpointkit.Registry()
    untick.register(_Keyboard("keys", "keyboard", resources=("radio",)))
    remember(untick)
    untick.enable(desk, "Keyboard", endpointkit.USE, False)
    check(desk not in json.loads(read()).get("_device_rows", {}), "unticking also drops a restored automatic name")

    source.set_device_setting(desk, "sensitivity", 3)
    saved = endpointkit.Registry()
    remember(saved)
    device = saved.find_device(desk, include_saved=True)
    check(device is not None and device.name == "Desk keyboard" and device.state == endpointkit.UNAVAILABLE,
          "a device with only a setting stays listed while absent")
    check(saved.device_setting(desk, "sensitivity") == 3, "an unticked device keeps its settings")
    saved.set_device_setting(desk, "sensitivity", None)
    check(saved.find_device(desk, include_saved=True) is None, "clearing the last setting drops the absent row")
    after_clear = endpointkit.Registry()
    remember(after_clear)
    check(after_clear.find_device(desk, include_saved=True) is None, "a cleared row stays gone after restart")

    source.set_device_setting(desk, "sensitivity", None)
    source.set_device_setting(desk, "name", "Studio keys")
    named = endpointkit.Registry()
    remember(named)
    device = named.find_device(desk, include_saved=True)
    check(device is not None and device.name == "Studio keys", "a user name takes precedence over the device label")
    named.forget(desk)
    check(named.find_device(desk, include_saved=True) is None, "an absent device can be forgotten")

    unnamed = endpointkit.Registry()
    remember(unnamed)
    unnamed.set_device_setting(desk, "name", "Desk keyboard")
    check(json.loads(read()).get("devices", {}).get(desk) == {"name": "Desk keyboard"},
          "a user name alone keeps a row even if the name matches the label")

    replace('{"_devices":{"bt:desk":"Desk keyboard"}}')
    named = endpointkit.Registry()
    remember(named)
    named.set_device_setting("usb:local", "keep_on_start", True)
    check(json.loads(read()).get("devices", {}).get(desk) == {"name": "Desk keyboard"},
          "a name in an older store keeps a row while absent")

    replace('{"_devices":{"bt:desk":"Desk keyboard"},'
            '"_device_rows":{"bt:desk":["Desk keyboard",["keyboard:desk"]]},'
            '"_enabled":{"keys":["keyboard:desk"]},'
            '"_device_settings":{"usb:local":{"keep_on_start":true}}}')
    legacy = endpointkit.Registry()
    remember(legacy)
    devices = legacy.devices("bt", include_saved=True)
    check(len(devices) == 1 and devices[0].name == "Desk keyboard",
          "an older row without a transport keeps its label and tick")
    check(legacy.device_setting(desk, "name") is None, "an older automatic label stays automatic")
    check(legacy.device_setting("usb:local", "keep_on_start") is True, "older device settings survive")
    legacy.forget(desk)
    check(not legacy.enabled("keys"), "forgetting a migrated row clears its tick")

    source.set_device_setting(desk, "name", "Studio keys")
    source.enable(desk, "Keyboard", endpointkit.USE)
    source.forget(desk)
    persisted = json.loads(read())
    check(desk not in persisted.get("_device_rows", {}), "forgetting drops a named device")
    check("keyboard:desk" not in persisted.get("enabled", {}).get("keys", []), "forgetting drops its tick")
    check(desk not in persisted.get("devices", {}), "forgetting drops its settings")
    after_forget = endpointkit.Registry()
    remember(after_forget)
    check(after_forget.find_device(desk, include_saved=True) is None, "a forgotten device is gone after restart")

for stored_inputs in (
    {"keys": ["keyboard:desk"], "gamepad": ["pad:desk"], "audio.out": ["speaker:main"],
     "_enabled": {"pointer": ["mouse:remote"], "audio.out": ["speaker:other"]}},
    {"selection": {"keys": ["keyboard:desk"], "gamepad": ["pad:desk"], "audio.out": ["speaker:main"]},
     "enabled": {"pointer": ["mouse:remote"], "audio.out": ["speaker:other"]},
     "auto": {"gamepad": False}},
):
    _write_file(kept_path, json.dumps(stored_inputs))
    script = endpointkit.Registry()
    writes = []
    script.set_store({}, on_save=writes.append)
    _bluetooth_hid = connections.bluetooth_hid
    has_bluetooth = "selection" not in stored_inputs
    connections.bluetooth_hid = lambda registry: has_bluetooth
    check(connections.inputs(script, kept_path) == has_bluetooth, "a script reports whether Bluetooth inputs are available")
    connections.bluetooth_hid = _bluetooth_hid
    check(script.chosen("keys") == ["keyboard:desk"] and script.enabled("pointer") == ["mouse:remote"],
          "a script brings back input choices and absent ticks")
    check(script.chosen("gamepad") == ["pad:desk"], "a script brings back the chosen gamepads")
    if "auto" in stored_inputs and getattr(script, "auto", None) is not None:
        check(not script.auto("gamepad"), "a script brings back the automatic gamepad preference")
    check(not script.chosen("audio.out") and not script.enabled("audio.out") and not writes,
          "a script imports only input lists, without saving")
    script.select("keys", None)
    check(len(writes) == 1, "a script leaves the existing writer attached")

os.remove(kept_path)

if FAILS:
    print("%d checks failed" % len(FAILS))
    sys.exit(1)
print("connections: all checks passed on", sys.implementation.name)
