# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The endpointkit providers this device has, registered once for the picker and the bar.

The Shell calls `register` the first time it makes the picker or the status
bar, so their lists show what the device really has::

    from applibs.app import connections

    connections.register()

On a board with Wi-Fi that's `wifinet`, the networks in range, joined from
the picker. Every board also gets the sound outputs its firmware can drive:
its own output (and its ``audio_out`` then plays wherever ``audio.out`` is
chosen; a board with none, such as a headless one, gets an ``audio_out``
that plays on the Bluetooth speaker or USB sound card chosen there) and microphones (its ``pcm_in`` records from wherever ``audio.in``
is chosen), the USB host port's devices, Bluetooth audio: speakers, the
board as a speaker a phone plays to, a phone's calls and a headset
(`audiodev.bt_audio`), and the board's own MIDI links, through midiports:
the board as a USB-MIDI device to a USB host, BLE-MIDI a computer or a phone
connects to, and a MIDI socket where the board config has one. Its serial
ports are listed under ``serial``: the UARTs its board config names, and
Bluetooth and Bluetooth LE serial links it can serve (`boardserial`).
Links also lists nearby ESP-NOW peers (``espnow.peer``) and Thread networks
(``thread.net``) on boards with the corresponding radios. These providers
start their radios only when their kinds are scanned in Links. What
the firmware lacks is left out without a word. Its flash, SD card and a USB
flash drive are listed under Storage (`applibs.app.storage`), what it can be to a
connected USB host under "Keyboard to", "Network to", "Share over USB" and the rest
(``usbdev.device.endpoints``), the Bluetooth keyboards, mice and gamepads it can use
(`bluetooth_hid`), its own Bluetooth keyboard, mouse and gamepad
(``endpointkit.providers.btdevice``) and, on a Pico W, a paired phone's Bluetooth tethering
(``btnet``). A phone tethered on the USB host port is a network like Wi-Fi.
A board whose screen is drawn in memory can be mirrored to a browser from
"Cast to": it's off until chosen
there, and the browser asks for the board's WebREPL password. Looking for
TVs costs a board time on every screen, so a board looks only while
Settings' Second screen page is open (`applibs.app.receivers`).

A board with its own camera (cameraio, and a ``camera`` role in its
``board_peripherals``) lists it under ``camera``. An ESP32-P4 with castio
lists what it casts to under ``cast.target``: the board's own HLS and
RTSP streams, and the Miracast receivers it has found since it started.
Settings' Second screen page adds each one it finds, and the second screen
(`applibs.app.secondscreen`) asks again for the one chosen before.

The USB host port's devices come from `usb_host`. Home starts the port
automatically on supported boards, so a USB keyboard can type into text fields
and a USB sound card appears in Connections. If a USB host is using the
same controller, startup waits and Home can try again later.
On an ESP32-S2 or S3, a program has to start the host explicitly.

On a computer it's everything the computer's own libraries can list, each
one only where it's installed: `hostnet` for the operating system's network
link (reported only), audiodev's sound outputs and inputs, midiports' MIDI
ports, displaydev's keyboard, mouse and gamepads, castdisplay's Rokus and
DLNA renderers (TVs and speakers that play a link) and, on CPython with
ffmpeg, hostcamera's cameras.

In a browser page it's what the browser lets a page reach: its speakers and
microphones, through audiodev, Web MIDI's ports and the page's other tabs,
through midiports, the gamepads the browser shows it, through
displaydev, and the serial ports the person lets it use, through webserial.
A browser offers MIDI only once the person allows
it, so until then each MIDI kind lists one "Allow MIDI" entry, and tapping it
in the picker has the browser ask.

On an Android phone (the Runner) it's what the phone lists itself: its
speaker, microphones, headsets and USB or Bluetooth sound, through audiodev,
USB, Bluetooth LE and virtual MIDI ports, through midiports, and its
keyboards and gamepads, through displaydev, with the assistants. Android asks
for nothing here, and a library the Runner lacks is left out without a word.

A board with Wi-Fi and a computer list "OSC on port 8000" under ``osc``
(`hmilink.endpoints`): choosing it listens for an OSC app such as TouchOSC,
and the app that's open drives from it when it hands its hmilink device to
`control`, as Backline does.

Every device lists the assistant servers in its ``assistants.json``
(`applibs.app.assistants`) under ``assistant``, whether or not an app that talks
to one has run.

On a board or a computer the device's choices are kept in the data root
(`remember_in_data`), except the network's, which is whatever is up, and
the ones a provider says aren't kept: the board's USB roles come back off,
apart from the SD card shared as a drive.

A browser page starts again for every app opened from Home, so there the
choices are kept in the page's storage (`remember_in_page`) and come back
when it does.

An app hears a choice move with `AppScope.follow`, and `device` turns what
it hears into the name a computer's audio backend opens. On a board it
opens ``audio_out`` again, which plays on the new choice.
"""

import errno
import sys

from ._board import _has_role

try:
    import endpointkit
except ImportError:
    endpointkit = None

#: The platforms where the operating system owns networking.
HOSTS = ("linux", "win32", "darwin")

#: The platforms that are a browser page: MicroPython's WebAssembly port and Pyodide.
BROWSERS = ("webassembly", "emscripten")

#: The app that opens what's chosen under a kind, by the kind: the picker
#: opens it when a tap chooses one (`opens`).
OPENS = {"serial": "terminal"}

#: Chips eligible for automatic USB host startup and whether to use full speed.
#: A USB host using the same controller can defer automatic startup.
#: On an ESP32-S2 or S3 the host and the REPL share the one port, so the
#: host port is used there only once something else has started it.
USB_HOST_APART = {"ESP32P4": False, "ESP32S31": False, "STM32H747": True}

# The kinds usbdev.host.endpoints registers (its KINDS), which can't be
# imported to ask while the host is off.
_USB_HOST_KINDS = ("audio.out", "audio.in", "midi.in", "midi.out", "keys", "pointer", "gamepad",
                   "camera", "storage", "serial", "net")

_done = []
_todo = []  # while `start` waits: [registry, store setup still due, names, providers left]
_usb = []
_usb_busy = False
_EBUSY = getattr(errno, "EBUSY", 16)


def _wifi(require_role=True):
    """True when the board and firmware support a Wi-Fi station."""
    if sys.implementation.name == "circuitpython":
        try:
            import wifi  # noqa: F401
        except ImportError:
            return False
        return True
    if require_role and not _has_role("wlan"):
        return False
    try:
        import network
    except ImportError:
        return False
    return hasattr(network, "WLAN")


def _hostnet(registry):
    import hostnet

    hostnet.register(registry)


def _hostcamera(registry):
    import hostcamera

    if hostcamera.subprocess is None:
        return False  # MicroPython has no way to run ffmpeg
    hostcamera.register(registry)


def _audiodev(registry):
    from audiodev import endpoints

    endpoints.register(registry)


def _midiports(registry):
    from midiports import endpoints

    endpoints.register(registry)


def _displaydev(registry):
    from displaydev import endpoints

    endpoints.register(registry)


def _webserial(registry):
    from endpointkit.providers import webserial

    webserial.register(registry)


def _castdisplay(registry):
    from castdisplay import endpoints

    endpoints.register(registry)
    renderers = getattr(endpoints, "register_renderers", None)
    if renderers is not None:  # a castdisplay from before DLNA lists Rokus only
        renderers(registry)


def _board_audio(registry):
    import board_peripherals
    from audiodev import endpoints

    if getattr(board_peripherals, "audio_out", None) is None:
        if not _speakers_elsewhere():
            return False  # no audio out, and nowhere else to play
    elif "audio_out" not in getattr(board_peripherals, "FACTORY_ROLES", ()):
        return False  # an audio out that can't be routed
    endpoints.route(board_peripherals, registry)
    from . import volume

    volume.install(board_peripherals)   # what it opens plays at the device's volume
    return True


def _speakers_elsewhere():
    # A board with no audio of its own still plays on a Bluetooth speaker or
    # a USB sound card chosen under Audio out.
    try:
        import btclassic
    except ImportError:
        btclassic = None
    if btclassic is not None and hasattr(btclassic, "AudioSource"):
        return True
    # The USB sound card can become available after the USB host disconnects.
    return _usb_host_start() is not None


def _usb_host(registry):
    return usb_host(registry)


#: The btclassic profiles `audiodev.bt_audio` lists as audio endpoints.
BT_AUDIO = ("AudioSource", "AudioSink", "HandsFree", "AudioGateway")


def _bt_audio(registry):
    import btclassic

    if not any(hasattr(btclassic, name) for name in BT_AUDIO):
        return False  # btclassic without Bluetooth audio
    from audiodev import bt_audio

    bt_audio.register(registry)
    return True


def _bthid(registry):
    return bluetooth_hid(registry)


def _board_midi(registry):
    from midiports import endpoints, onboard

    if not onboard.links():
        return False  # no USB device, Bluetooth LE or MIDI socket here
    endpoints.register(registry)
    return True


def _serial(registry):
    from endpointkit.providers import boardserial

    if not boardserial.available():
        return False  # no UART in the board config, and no Bluetooth
    boardserial.register(registry)
    return True


def _lora(registry):
    from endpointkit.providers import lora as loraradio

    try:
        loraradio.register(registry)
    except OSError:
        return False  # no LoRa radio in the board config
    return True


def _espnow(registry):
    if sys.implementation.name == "circuitpython" or not _wifi():
        return False  # CircuitPython's espnow uses a different API
    import espnow  # noqa: F401
    from endpointkit.providers import espnow as espnowpeers

    espnowpeers.register(registry)
    return True


def _thread(registry):
    import openthread  # noqa: F401
    from endpointkit.providers import thread as threadnet

    threadnet.register(registry)
    return True


def _medialink(registry):
    from medialink import endpoints

    if sys.platform not in HOSTS and not _wifi(require_role=False):
        return False  # a board with no Wi-Fi has no network to find peers on
    endpoints.register(registry)
    return True


def _ethernet(registry):
    from endpointkit.providers import eth as ethnet

    import board_peripherals

    if getattr(board_peripherals, "ethernet", None) is None:
        return False  # no Ethernet port on this board
    ethnet.register(registry)
    return True


if endpointkit is not None:

    class BoardCamera(endpointkit.Provider):
        """The board's own camera under ``camera``: one endpoint, ``board-camera:csi``.

        Its ``caps["type"]`` is ``"csi"``. Choosing it opens nothing: an app
        opens the camera with ``board_peripherals.camera()``, as before.
        """

        kind = "camera"
        name = "board-camera"

        def scan(self):
            return [self.endpoint("csi", "Board camera", caps={"type": "csi"})]


def _board_camera(registry):
    try:
        import cameraio
    except ImportError:
        return False  # a firmware without cameraio
    import board_peripherals

    if not hasattr(board_peripherals, "camera"):
        return False  # no camera on this board
    available = getattr(cameraio, "available", None)
    if available is not None and not available():
        return False  # cameraio built in, but not for this chip
    registry.register(BoardCamera())
    return True


def _castif(registry):
    try:
        import castio  # noqa: F401
    except ImportError:
        return False  # only an ESP32-P4 has castio
    from castdisplay import endpoints

    register = getattr(endpoints, "register_receivers", None)
    if register is None:
        return False  # a castdisplay from before castio's targets
    # Nothing is kept: each receiver listed is one that answered.
    register(registry)
    return True


def _storage(registry):
    from . import storage

    return storage.register(registry) is not None


def _usb_device(registry):
    if sys.implementation.name == "circuitpython":
        from usbdev.device import cpusb as endpoints
    else:
        from usbdev.device import endpoints

    try:
        return bool(endpoints.register(registry))
    except OSError:
        return False  # firmware that can't be a USB device


def _bt_device(registry):
    from endpointkit.providers import btdevice

    btdevice.register(registry)
    return True


def _bt_tether(registry):
    if sys.platform != "rp2":
        return False  # only the Pico W's Bluetooth stack has PAN
    from endpointkit.providers import bt as btnet

    btnet.register(registry)
    return True


def _assistants(registry):
    from . import assistants

    assistants.register(registry)


def _osc(registry):
    from hmilink import endpoints

    if sys.platform not in HOSTS and not _wifi(require_role=False):
        return False  # a board with no Wi-Fi has no network for OSC
    endpoints.register(registry)
    return True


def control(scope, device):
    """Let what Connections offers for control drive *device*, the
    `hmilink.Device` of the app *scope* belongs to, until it closes: OSC,
    when it's chosen, from an OSC app such as TouchOSC. Returns True when
    this hmilink can, and False where it's too old to."""
    try:
        from hmilink import endpoints
    except ImportError:
        return False
    scope.on_close(endpoints.serve(device))
    return True


def _mirror(registry):
    from castdisplay import endpoints

    register = getattr(endpoints, "register_mirror", None)
    if register is None:
        return False  # a castdisplay from before the mirror
    drv = getattr(sys.modules.get("board_config"), "display_drv", None)
    if drv is None or not hasattr(drv, "framebuffers") or drv.framebuffers() is None:
        return False  # no screen in memory to send
    from . import keys

    register(registry, push_key=keys.push)
    return True


#: A board's providers beside wifinet: the name `register` reports, and what
#: registers it, returning False when the firmware can't drive it. The apps
#: that need more register it when they open (Settings' Second screen page
#: registers castdisplay).
BOARD_PROVIDERS = (
    ("audiodev", _board_audio),
    ("usb.host", _usb_host),
    ("ethernet", _ethernet),
    ("btclassic", _bt_audio),
    ("bthid", _bthid),
    ("midiports", _board_midi),
    ("serial", _serial),
    ("mirror", _mirror),
    ("cameraio", _board_camera),
    ("castio", _castif),
    ("loraradio", _lora),
    ("espnowpeers", _espnow),
    ("threadnet", _thread),
    ("medialink", _medialink),
    ("storage", _storage),
    ("usb.device", _usb_device),
    ("btdevice", _bt_device),
    ("btnet", _bt_tether),
    ("osc", _osc),
    ("assistants", _assistants),
)

#: A browser page's providers: the name `register` reports, and what registers it.
WEB_PROVIDERS = (
    ("audiodev", _audiodev),
    ("midiports", _midiports),
    ("displaydev", _displaydev),
    ("webserial", _webserial),
    ("assistants", _assistants),
)

#: A phone's providers: the name `register` reports, and what registers it.
#: The Android Runner's sound routes and MIDI ports come from the phone itself.
ANDROID_PROVIDERS = (
    ("audiodev", _audiodev),
    ("midiports", _midiports),
    ("displaydev", _displaydev),
    ("assistants", _assistants),
)

#: A computer's providers: the name `register` reports, and what registers it.
HOST_PROVIDERS = (
    ("hostnet", _hostnet),
    ("audiodev", _audiodev),
    ("midiports", _midiports),
    ("displaydev", _displaydev),
    ("castdisplay", _castdisplay),
    ("hostcamera", _hostcamera),
    ("medialink", _medialink),
    ("osc", _osc),
    ("assistants", _assistants),
)


def name_page(name_of):
    """In a browser, have the page's other tabs call this one what
    *name_of()* returns, asked each time they list it, so a picker there
    offers "Tab: Synth Station". Does nothing anywhere else, or with a
    midiports from before the tabs."""
    if sys.platform not in BROWSERS:
        return
    try:
        from midiports import tabs
    except ImportError:
        return
    tabs.name_of = name_of


def register(registry=None):
    """Register the device's providers in *registry* (endpointkit's own when
    None), once; later calls do nothing. Returns the names registered.

    A computer's or a phone's library that isn't installed is left out without a word.
    One that's installed but can't start here (no sound backend, no MIDI on
    this system) is left out with a line saying why. On a board, a
    library the firmware has but can't use (no USB host, no Bluetooth
    audio, no serial port) is left out without a word. On an Android phone
    it's the sound routes, MIDI ports, keyboards and gamepads the phone lists
    (`ANDROID_PROVIDERS`).
    """
    if _done:
        return _done[0]
    if endpointkit is None:
        return []  # the picker and the bar have nothing to show either
    if not _todo:
        _begin(registry)
    if _done:
        return _done[0]
    registry, store_later, names, providers = _todo
    # One at a time off the list, so a provider that asks for the rest while
    # it registers doesn't register any of them twice.
    while providers:
        name, add = providers.pop(0)
        try:
            if add(registry) is False:
                continue
        except ImportError:
            continue
        except Exception as exc:  # noqa: BLE001 - one library can't keep the rest off the picker
            print("applibs.app.connections: no %s here: %s" % (name, exc))
            continue
        names.append(name)
    if _done:
        return _done[0]
    if store_later is not None:
        store_later(registry)
    del _todo[:]
    _done.append(names)
    return names


def start(registry=None):
    """Register the device's network in *registry* now, and leave its other
    providers and the kept choices for `register`, which a status bar's
    first frame doesn't wait for. Returns the names registered so far.

    On a board with Wi-Fi that's `wifinet`; elsewhere nothing registers
    until `register`. `register` then registers the rest in *registry*, in
    the order it would have all along, and brings back the kept choices
    for them. With plug and play, restore choices before providers scan,
    so devices already plugged in use the saved order and preferences.
    Once everything is registered, calling it does nothing.
    """
    if _done:
        return _done[0]
    if endpointkit is None:
        return []
    if not _todo:
        _begin(registry)
    return _done[0] if _done else list(_todo[2])


def pending():
    """True after `start` until `register` has registered the rest."""
    return bool(_todo)


def _begin(registry):
    own = registry is None
    registry = registry if registry is not None else endpointkit.registry
    names = []
    providers = BOARD_PROVIDERS
    if _wifi():
        from endpointkit.providers import wifi as wifinet

        wifinet.register(registry)
        names.append("wifinet")
    elif sys.platform in HOSTS:
        providers = HOST_PROVIDERS
    elif sys.platform in BROWSERS:
        providers = WEB_PROVIDERS
    elif sys.platform == "android":
        providers = ANDROID_PROVIDERS
    store = remember_in_page if sys.platform in BROWSERS else _remember_at_boot if own else None
    early = store is not None and getattr(registry, "auto", None) is not None
    _todo[:] = [registry, None if early else store, names, list(providers)]
    if early:
        # Restore before a provider scans, including USB started by appdev
        # while the remaining providers wait for the Shell's first frame.
        store(registry)


#: Where a browser page keeps its choices: the page's localStorage, by this key.
PAGE_KEY = "omnipython-connections"


def _page_storage():
    """The page's ``localStorage``, or None where there's none to use."""
    try:
        import js

        return js.localStorage
    except Exception:  # noqa: BLE001 - no js, no storage, or storage refused
        return None


def remember_in_page(registry, storage=None):
    """Keep *registry*'s choices and device ticks in the browser storage, and bring
    back the ones kept before. A page starts again for each app opened from
    Home, so without this a choice made in Home's Connections would be gone
    by the time the app opens. *storage* stands in for ``localStorage``.
    Returns True when the choices are kept."""
    import json

    storage = storage if storage is not None else _page_storage()
    if storage is None:
        return False

    def read():
        try:
            return json.loads(storage.getItem(PAGE_KEY) or "{}")
        except Exception as exc:  # noqa: BLE001 - nothing kept, or not ours to read
            print("applibs.app.connections: the page's kept choices can't be read: %s" % exc)
            return {}

    def write(out):
        try:
            storage.setItem(PAGE_KEY, json.dumps(out))
        except Exception as exc:  # noqa: BLE001 - storage full or refused
            print("applibs.app.connections: the page's choices can't be kept: %s" % exc)

    _remember(registry, read, write)
    return True


def _saved_lists(source, kinds):
    if not isinstance(source, dict):
        return {}
    return {kind: source[kind] for kind in kinds if isinstance(source.get(kind), list)}


def _saved_state(registry, kept, kinds, *, startup=False):
    if not isinstance(kept, dict):
        kept = {}
    selection = _saved_lists(kept.get("selection", kept), kinds)
    # Home can start while an automatic pick is still being recorded.
    # Later imports preserve choices the user has already made.
    return {
        "selection": {kind: ids for kind, ids in selection.items()
                      if startup or kind not in endpointkit.KINDS or not registry.chosen(kind)
                      or registry.last_auto(kind) is not None},
        "enabled": _saved_lists(kept.get("enabled", kept.get("_enabled")), kinds),
    }


def _remember(registry, read, write, skip=(), *, startup=False):
    # Commit only the final route if a polling timer reports a device during
    # the read. The import replaces any automatic choice for a saved kind.
    with registry.batch():
        _import_kept(registry, read(), write, skip, startup=startup)


def _import_kept(registry, kept, write, skip, *, startup=False):
    kept = kept if isinstance(kept, dict) else {}
    waiting = {}
    # Some providers declare their kinds when they register.
    for group in (kept.get("selection", kept), kept.get("enabled", kept.get("_enabled"))):
        if isinstance(group, dict):
            waiting.update({kind: None for kind, ids in group.items() if isinstance(ids, list)})

    def kinds():
        known = tuple(kind for kind in endpointkit.KINDS if kind not in skip)
        return known + tuple(kind for kind in waiting if kind not in endpointkit.KINDS and kind not in skip)

    state = dict(kept)
    state.update(_saved_state(registry, kept, kinds(), startup=startup))
    if "devices" not in state:
        state["devices"] = _legacy_device_settings(kept)

    def save(snapshot):
        for key in ("selection", "enabled"):
            snapshot[key] = _kept_lists(registry, snapshot[key], kinds(), keep_empty=(key == "selection"))
        write(snapshot)

    registry.set_store(state, on_save=save)


def _legacy_device_settings(kept):
    settings = kept.get("_device_settings")
    devices = {device_id: dict(values) for device_id, values in settings.items()
               if isinstance(values, dict)} if isinstance(settings, dict) else {}
    rows = kept.get("_device_rows")
    names = kept.get("_devices")
    if isinstance(names, dict):
        for device_id, name in names.items():
            if not isinstance(name, str) or not name:
                continue
            row = rows.get(device_id) if isinstance(rows, dict) else None
            if (isinstance(row, list) and len(row) == 2 and isinstance(row[0], str)
                    and isinstance(row[1], list)):
                continue  # This label came from the provider.
            devices.setdefault(device_id, {}).setdefault("name", name)
    return devices


def _kept_lists(registry, groups, kinds, *, keep_empty=False):
    # EndpointKit keeps a selection entry empty only for an explicit choice.
    out = {}
    for kind in kinds:
        ids = [endpoint_id for endpoint_id in groups.get(kind, ()) if _kept(registry, endpoint_id)]
        if ids or (keep_empty and kind in groups and not groups[kind]):
            out[kind] = ids
    return out


def _kept(registry, endpoint_id):
    """True when *endpoint_id* is kept across a restart: its provider's
    ``keeps`` says, for a provider that keeps some endpoints and not others
    (the SD card as a USB drive and not a USB keyboard), else its
    ``remember``. An id whose provider isn't registered is kept."""
    for p in registry.providers():
        if endpoint_id.startswith(p.name + ":"):
            keeps = getattr(p, "keeps", None)
            if keeps is not None:
                return keeps(endpoint_id[len(p.name) + 1:])
            return getattr(p, "remember", True)
    return True


#: Where the device's choices are kept: this file in the data root.
DATA_FILE = ".connections.json"

#: Kinds whose choice isn't kept across a restart. The network is what is up
#: when the device starts (a link nobody here brought up stays the default),
#: so a saved choice of it would fight that.
NOT_KEPT = ("net",)


def _remember_at_boot(registry):
    return _remember_in_data(registry, None, startup=True)


def remember_in_data(registry, path=None):
    """Keep *registry*'s choices and device ticks in the data root (``.connections.json``,
    beside the hidden-apps list) and bring back the ones kept before, so
    the audio output, MIDI inputs and the rest are where you left them after
    a restart. A choice whose endpoint isn't found yet stays chosen and
    starts when it shows up (a USB speaker the host finds a second after
    boot). Returns True when the choices are kept."""
    return _remember_in_data(registry, path)


def _remember_in_data(registry, path, *, startup=False):
    import json

    from . import data

    if path is None:
        root = data.root()
        try:
            data.makedirs(root)
        except OSError as exc:
            print("applibs.app.connections: no place to keep choices: %s" % exc)
            return False
        path = data.join(root, DATA_FILE)

    def read():
        try:
            with open(path) as f:
                return json.load(f)
        except OSError:
            return {}
        except ValueError:
            print("applibs.app.connections: %s isn't JSON; starting with no kept choices" % path)
            return {}

    def write(out):
        try:
            with open(path, "w") as f:
                json.dump(out, f)
        except OSError as exc:  # no room or a read-only root
            print("applibs.app.connections: the choices can't be kept: %s" % exc)

    _remember(registry, read, write, skip=NOT_KEPT, startup=startup)
    return True


def _machine():
    """The chip this firmware was built for, as ``sys.implementation._machine``
    names it, without dashes: ``"ESP32P4"``. Empty on a computer."""
    return getattr(sys.implementation, "_machine", "").replace("-", "").upper()


def _board():
    """True on a board running MicroPython: a computer's pyusb, or
    CircuitPython's usb.core, isn't the host port `usb_host` drives."""
    return sys.platform not in HOSTS and sys.implementation.name == "micropython"


def _usb_host_start():
    """How to start this board's USB host port: ``{"full_speed": ...}``,
    ``{}`` when it's running already, or None where Home doesn't start
    the port automatically."""
    if not _board():
        return None
    try:
        import usb.core
    except ImportError:
        return None
    if usb.core.stats() is None:
        return None
    # A board config's usb_host_port overrides the chip list, as in appdev.hid.
    board_config = sys.modules.get("board_config")
    try:
        port = board_config.usb_host_port
    except AttributeError:
        port = None
    else:
        if not (isinstance(port, bool) or (isinstance(port, str) and port == "full_speed")):
            raise ValueError('usb_host_port must be True, False or "full_speed"')
    if usb.core.running():
        return {}
    if port is False:
        return None
    if port is not None:
        return {"full_speed": port == "full_speed"}
    machine = _machine()
    for chip, full_speed in USB_HOST_APART.items():
        if chip in machine:
            return {"full_speed": full_speed}
    return None


def usb_host_ours():
    """Whether the board's policy lets a program start or join the USB host.

    A USB host on the same controller can still make the start wait.
    """
    return _usb_host_start() is not None


def start_usb_host(**options):
    """Start or join the USB host. Return False if a USB host is using the port."""
    global _usb_busy
    import usb.core

    try:
        usb.core.start(**options)
    except OSError as e:
        if (getattr(e, "errno", None) or (e.args and e.args[0])) != _EBUSY:
            raise
        _usb_busy = True
        return False
    _usb_busy = False
    return True


def usb_host_status(kind=None):
    """Describe a refused USB host start, or return an empty string.

    Args:
        kind (str): An endpoint kind, to ask only about what a USB device
            could add to it. None asks about the host itself.
    """
    global _usb_busy
    if not _usb_busy or (kind is not None and kind not in _USB_HOST_KINDS):
        return ""
    import usb.core

    if usb.core.running():
        _usb_busy = False  # another caller, such as appdev, started it
        return ""
    return "A USB host is using this port."


def usb_host(registry=None):
    """Register what's plugged into this board's USB host port
    (`usbdev.host.endpoints`), once, starting the port when automatic
    startup is allowed; returns True when it's registered.

    False on a computer, on firmware without a USB host, on a board whose
    host is reserved for an explicit start, and where endpointkit or
    usbdev-host-endpoints isn't installed. If a USB host is using the
    controller, a later call can try again.
    """
    if _usb:
        return _usb[0]
    ok = False
    start = _usb_host_start() if endpointkit is not None else None
    if start is not None:
        try:
            from usbdev.host import endpoints
        except ImportError:
            endpoints = None
            print("applibs.app.connections: install usbdev-host-endpoints to use the USB host port's keyboards and devices")
        if endpoints is not None:
            reg = registry if registry is not None else endpointkit.registry
            if start:
                # Join the host if something started it while the imports ran.
                start = _usb_host_start()
                if start is None or (start and not start_usb_host(**start)):
                    return False
            # An appdev App on the board may have registered it first, to
            # follow the mice and keyboards there.
            if not _usb_registered(reg, endpoints):
                endpoints.register(reg, start=False)
            ok = True
    _usb.append(ok)
    return ok


def _usb_registered(registry, endpoints):
    provider = getattr(endpoints, "UsbProvider", None)
    return provider is not None and any(isinstance(p, provider) for p in registry.providers())


#: Where the Bluetooth keyboards, mice and gamepads paired here are kept:
#: this file in the data root.
BTHID_FILE = ".bluetooth-hid.json"

_bt = []


def bluetooth_hid(registry=None):
    """Register the Bluetooth keyboards, mice and gamepads this board can
    pair with (``bthid``), once; returns True when they're registered.

    The ones paired before are listed from `BTHID_FILE` in the data root,
    and the radio stays off until something scans or one is chosen. False
    on a computer or in a browser, whose own system pairs them, on firmware
    with neither Bluetooth Classic nor Bluetooth LE, and where endpointkit
    or bthid isn't installed.
    """
    if _bt:
        return _bt[0]
    ok = False
    try:
        from endpointkit.providers import bthid
    except ImportError:
        bthid = None
    if endpointkit is not None and bthid is not None and (bthid.classic_available() or bthid.ble_available()):
        from . import data

        store = None
        root = data.root()
        try:
            data.makedirs(root)
            store = data.join(root, BTHID_FILE)
        except OSError as exc:
            print("applibs.app.connections: Bluetooth devices paired here won't be kept: %s" % exc)
        bthid.register(registry if registry is not None else endpointkit.registry, store=store)
        ok = True
    _bt.append(ok)
    return ok


#: The kinds whose kept choices a script brings back (`inputs`).
INPUT_KINDS = ("keys", "pointer", "gamepad")


def inputs(registry=None, path=None):
    """Bring the input devices chosen on the device into a script that runs
    on its own (`applibs.app.launcher.run_pending_script`): register the
    Bluetooth ones (`bluetooth_hid`) and restore the choices and ticks for
    keyboards, mice and gamepads. The script's ``appdev.App`` then reads them,
    including ones on the USB host port. Returns True when Bluetooth input
    devices are registered.

    Nothing is saved back: the device's choices stay as they were.
    """
    if endpointkit is None:
        return False
    import json

    from . import data

    reg = registry if registry is not None else endpointkit.registry
    if path is None:
        path = data.join(data.root(), DATA_FILE)
    try:
        with open(path) as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return bluetooth_hid(registry)  # nothing kept, or a file Home will report itself
    state = _saved_state(reg, kept, INPUT_KINDS)
    auto = kept.get("auto") if isinstance(kept, dict) else None
    if isinstance(auto, dict):
        state["auto"] = {kind: auto[kind] for kind in INPUT_KINDS if kind in auto}
    reg.set_store(state)
    return bluetooth_hid(registry)


def device(endpoints):
    """The device name a computer's backend opens for the first of
    *endpoints* (what `AppScope.follow` hands its callback), or None for the
    system default: nothing chosen, or a board's endpoint, which names none
    because a board's ``audio_out`` follows the choice itself.

    Pass it on as ``device=`` only when it isn't None, since a board's
    ``audio_out`` takes no such argument.
    """
    for ep in endpoints:
        return ep.caps.get("device")
    return None


def opens(endpoint):
    """The name of the app that shows *endpoint* once it's chosen, or None
    when choosing it is all there is to do: a serial port opens in Terminal,
    and a phone or a camera under Storage in Photos."""
    if endpoint.kind == "storage":
        return "photos" if shares_photos(endpoint) else None
    return OPENS.get(endpoint.kind)


def shares_photos(endpoint):
    """Whether *endpoint*, under ``storage``, is a phone or a camera on the
    USB host port that shares its pictures over MTP or PTP, as opposed to a
    flash drive or a card."""
    if not endpoint.id.startswith("usb-storage:"):
        return False
    try:
        from usbdev.host import endpoints
        from usbdev.host.mtp import MTP
    except ImportError:
        return False
    dev = endpoints.device(endpoint)
    return dev is not None and MTP.match(dev)


class Sound:
    """A talking app's speaker and microphone, moving with the picker's choice.

    An app that talks through a medialink ``Intercom`` opens its output and
    input here, hands the intercom over with `attach`, and from then on a
    sound output or input chosen in the picker is opened and swapped in while
    the app runs::

        sound = connections.Sound(scope, audio)
        intercom = medialink.Intercom(link, sound.open_mic(), sound.open_speaker())
        sound.attach(intercom)

    A side that only listens passes ``mic=False``, and one that only talks
    ``speaker=False``. The speaker is swapped at once: the intercom opens it
    again on its next write, and what waits to play goes there. A microphone
    that's open (mid-turn, or listening hands-free) opens its replacement
    first, so no turn is cut. *on_error* hears why a device can't be opened,
    and the old one stays.
    """

    def __init__(self, scope, audio, mic=True, speaker=True, latency="low", on_error=None):
        self.audio = audio
        self.latency = latency
        self.on_error = on_error
        self.intercom = None
        self.out_device = device(scope.follow("audio.out", self._out_moved)) if speaker else None
        self.in_device = device(scope.follow("audio.in", self._in_moved)) if mic else None

    def open_speaker(self):
        """The speaker on the chosen output (not yet open: it opens on its first write)."""
        import boarddev

        kwargs = {} if self.out_device is None else {"device": self.out_device}
        return boarddev.pcm_out(self.audio, latency=self.latency, **kwargs)

    def open_mic(self):
        """The microphone on the chosen input."""
        import boarddev

        kwargs = {} if self.in_device is None else {"device": self.in_device}
        return boarddev.pcm_in(self.audio, **kwargs)

    def attach(self, intercom):
        """Swap *intercom*'s sound devices from now on when the choice moves."""
        self.intercom = intercom

    def _fail(self, what, error):
        if self.on_error is not None:
            self.on_error("Can't use that %s: %s" % (what, error))

    def _out_moved(self, endpoints):
        self.out_device = device(endpoints)
        intercom = self.intercom
        if intercom is None or intercom.speaker is None:
            return
        try:
            new = self.open_speaker()
        except (OSError, ImportError, ValueError, TypeError) as e:
            self._fail("output", e)
            return
        old, intercom.speaker = intercom.speaker, new
        old.close()

    def _in_moved(self, endpoints):
        self.in_device = device(endpoints)
        intercom = self.intercom
        if intercom is None or intercom.mic is None:
            return
        old = intercom.mic
        try:
            new = self.open_mic()
            if getattr(old, "is_open", False):
                new.open()
        except (OSError, ImportError, ValueError, TypeError) as e:
            self._fail("input", e)
            return
        intercom.mic = new
        old.close()


#: What a picture size is called in an app's settings, in pixels.
FRAME_SIZES = {"QQVGA": (160, 120), "QVGA": (320, 240), "VGA": (640, 480), "SVGA": (800, 600), "HD": (1280, 720)}


class HostCamera:
    """A computer's camera, the one chosen under ``camera``, moving when the choice does.

    An app that sends or saves pictures from a camera uses it as it would a
    board's: `take` gives one JPEG, `deinit` lets go of it. Opening a camera
    needs hostcamera (CPython and ffmpeg), which raises ``ImportError`` or
    ``OSError`` where there's none, for the app to say::

        camera = connections.HostCamera(scope, size="VGA", quality=60, on_error=say)
        jpeg = camera.take()

    When another camera is chosen while the app runs, the new one opens
    first, so one that won't open leaves the old camera running, and *on_error*
    hears why.

    Args:
        scope: the app's scope, whose close ends the camera.
        size (str): a name from `FRAME_SIZES`, or a ``(width, height)``.
        fps (int): pictures a second.
        quality (int): 1 (smallest) to 100 (best).
        on_error (callable): told, in words, why a chosen camera can't be opened.
    """

    def __init__(self, scope, size="VGA", fps=15, quality=60, on_error=None):
        import hostcamera

        self._hostcamera = hostcamera
        self.size = FRAME_SIZES[size] if isinstance(size, str) else size
        self.fps = fps
        # ffmpeg's JPEG quality runs 2 (best) to 31.
        self.quality = 2 + (100 - max(1, min(100, quality))) * 29 // 100
        self.on_error = on_error
        self.spec = device(scope.follow("camera", self._moved))
        self.camera = self._open(self.spec)
        scope.on_close(self.deinit)

    def _open(self, spec):
        return self._hostcamera.open_camera(spec, size=self.size, fps=self.fps, quality=self.quality)

    def _moved(self, endpoints):
        spec = device(endpoints)
        if self.camera is None or spec == self.spec:
            return
        try:
            new = self._open(spec)
        except (OSError, ImportError, ValueError) as e:
            if self.on_error is not None:
                self.on_error("Can't use that camera: %s" % (e,))
            return
        old, self.camera, self.spec = self.camera, new, spec
        old.deinit()

    def take(self):
        """The next picture as JPEG bytes, or None when the camera hasn't made one yet."""
        try:
            return self.camera.take(timeout=0.5)
        except self._hostcamera.NoPicture:
            return None

    capture_jpeg = take

    def deinit(self):
        """Let go of the camera."""
        camera, self.camera = self.camera, None
        if camera is not None:
            camera.deinit()
