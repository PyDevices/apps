# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The device's own General MIDI synth, "Board synth" under MIDI out, there for every app.

Turned on in Settings (it's on until turned off), the synth is listed under
MIDI out in Connections as ``synth:board``, and any app that writes MIDI
through ``midiports.endpoints.fan_out()`` plays it once it's chosen: MIDI
Controller's pads, a sequencer, a script. It keeps playing whichever app is
open, and it costs nothing until the first note::

    from appkit import synth

    synth.register()                      # the Shell does this once
    endpointkit.select("midi.out", "synth:board")
    out = midiports.endpoints.fan_out()
    out.write(b"\\x90\\x3c\\x64")          # middle C: the bank loads, then it sounds

The first note opens the SoundFont chosen in Settings, or the first ``.sf2``
where `appkit.places` keeps ``soundfonts``. The synth holds the card or USB
drive mounted while its bank is open, so switching apps never closes the
file under it. It plays through the output chosen under Audio out, and
moves when another is chosen.

It gives back what it can when it's quiet: after `QUIET_MS` with no MIDI
and nothing sounding it leaves the audio pump, and after `DROP_MS` it
closes the bank and lets the mount go. The bank's samples are kept within a
budget (`budget`), 2 MB on a board with 8 MB of memory, so an app opened
after it still has the heap it had.

On a computer the choice can be the computer's own General MIDI synth
instead ("General MIDI Synth" on Windows, FluidSynth or TiMidity on Linux):
"Board synth" then sends to that port and loads nothing. ``$SOUNDFONT``, when
it's set, is a computer's first choice.

With "MIDI in plays the synth" on, the MIDI inputs chosen under MIDI in play
it with no app open, read every `MIDI_MS`. An app that reads MIDI in itself
pins ``midi.in`` while it runs, and the synth leaves the inputs to it until
the pin goes.

The settings are kept in ``.services.json`` in the data root, under
``"synth"``: ``on``, ``soundfont`` (a path, ``"host:<port name>"`` for a
computer's synth, or None for the first found), ``budget`` (bytes, or None
for the board's own) and ``midi_in``.
"""

import gc
import json
import os
import sys

from multimer import ticks_diff, ticks_ms

from . import data, places

try:
    import midiports
    from midiports import endpoints as midi_endpoints
except ImportError:  # no midiports: nothing to list the synth under
    midiports = midi_endpoints = None

#: The file the device's services keep their settings in, in the data root.
SETTINGS_FILE = ".services.json"
#: This service's key in it.
KEY = "synth"
#: The local id of its one endpoint: ``synth:board``.
LOCAL_ID = "board"
LABEL = "Board synth"
RATE = 48000
CHANNELS = 2
#: Codec volume, 0 to 100, on a board that powers its codec itself.
CODEC_VOLUME = 85
#: With no MIDI for this long, and nothing sounding, the synth leaves the pump.
QUIET_MS = 30000
#: With no MIDI for this long, it closes the bank and lets the mount go.
DROP_MS = 600000
#: How often the parts move their notes on while it plays.
FILL_MS = 10
#: How often it fits its polyphony to the processor while it plays.
KEEP_UP_MS = 500
#: How often it looks for quiet.
WATCH_MS = 1000
#: How often "MIDI in plays the synth" reads the chosen inputs.
MIDI_MS = 4
#: The names a computer's own General MIDI synth is listed under.
HOST_SYNTHS = ("General MIDI Synth", "Microsoft GS Wavetable Synth", "FluidSynth", "TiMidity")
#: The prefix of a ``soundfont`` setting that names a computer's synth.
HOST = "host:"
SOUNDFONTS = "soundfonts"
#: The provider ``usb.host.endpoints`` lists the hub's MIDI devices under.
HUB_PROVIDER = "usb-midi-in"
BROWSERS = ("webassembly", "emscripten")
#: A computer rather than a board: appkit.data's test.
DESKTOP = data.desktop()

DEFAULTS = {"on": True, "soundfont": None, "budget": None, "midi_in": True}

_service = []  # the one Synth, once registered


def _getenv(name):
    fn = getattr(os, "getenv", None)
    return fn(name) if fn is not None else None


def _settings_path():
    return data.join(data.root(), SETTINGS_FILE)


def _read_all(path=None):
    try:
        with open(path or _settings_path()) as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def settings(path=None):
    """The synth's settings: `DEFAULTS` with what's kept laid over them."""
    out = dict(DEFAULTS)
    kept = _read_all(path).get(KEY)
    if isinstance(kept, dict):
        for k in DEFAULTS:
            if k in kept:
                out[k] = kept[k]
    return out


def save(changes, path=None):
    """Keep *changes* (a dict of settings) and apply them to the running synth.

    Turning it off takes "Board synth" off the list; on lists it again.
    Returns the settings now.
    """
    path = path or _settings_path()
    kept = _read_all(path)
    mine = kept.get(KEY)
    mine = dict(mine) if isinstance(mine, dict) else {}
    mine.update(changes)
    kept[KEY] = mine
    try:
        data.makedirs(data.root())
    except OSError:
        pass
    with open(path, "w") as f:
        json.dump(kept, f)
    now = settings(path)
    service = _service[0] if _service else None
    if service is not None:
        service.apply(now)
    elif now["on"] and changes.get("on"):
        register()
    return now


def soundfonts():
    """``[(path, bytes)]``: every ``.sf2`` where `appkit.places` keeps
    ``soundfonts``, each folder's in name order. A board's card and drive
    are mounted for the look, and stay mounted when something else holds them."""
    found = []
    places.hold(soundfonts)
    try:
        for path in places.files(SOUNDFONTS, (".sf2",)):
            try:
                size = os.stat(path)[6]
            except OSError:
                size = None
            found.append((path, size))
    finally:
        places.release(soundfonts)
    return found


def host_synths():
    """The computer's own General MIDI synths its MIDI system lists, by name;
    none on a board or in a browser."""
    if not DESKTOP or midiports is None:
        return []
    backend = _host_backend()
    if backend is None:
        return []
    names = []
    try:
        infos = backend.available()
    except Exception:  # noqa: BLE001 - no MIDI system: no host synth
        return []
    for info in infos:
        if info.direction not in (midiports.OUT, getattr(midiports, "INOUT", None)):
            continue
        for known in HOST_SYNTHS:
            if known.lower() in info.name.lower() and info.name not in names:
                names.append(info.name)
    return names


def _host_backend():
    finder = getattr(midi_endpoints, "_backend", None)
    return finder() if finder is not None else None


def budget():
    """The most bytes of samples the bank keeps on this device by default:
    a quarter of a board's heap, about 2 MB on a board with 8 MB; None on a
    computer, which keeps audioinstruments' own bound."""
    try:
        from soundmodule import engine
    except ImportError:
        return None
    return engine.board_cache_bytes()


class _Port(midiports.PortOut if midiports is not None else object):
    """"Board synth" opened: what's written goes to the synth."""

    def __init__(self, synth):
        self.synth = synth

    def write(self, buf, nbytes=None):
        n = len(buf) if nbytes is None else nbytes
        self.synth.write(buf, n)
        return n

    def close(self):
        pass


class Synth:
    """The synth service, and the midiports backend "Board synth" is listed by.

    Make it with `register`; `get` hands back the one running. An app that
    plays through it (midiEngine) takes the module with `load` and feeds it
    with `feed`; an app that writes MIDI just chooses ``synth:board``.

    Attributes:
        module: the ``soundmodule.engine.Module`` while the bank is open, else None.
        bank (str or None): the path of the bank open now.
        error (str or None): why the last note had nothing to play it.
        playing (bool): True while it's in the audio pump.
        loads (int): how many times the bank was opened.
    """

    DIRECTIONS = ("out",)
    NAMES = {"out": KEY}
    LOCAL_IDS = True

    def __init__(self, app=None, registry=None, settings_now=None):
        self.app = app
        self.registry = registry
        self.settings = settings_now if settings_now is not None else settings()
        self.module = None
        self.bank = None
        self.error = None
        self.out = None
        self.playing = False
        self.loads = 0
        self.master = None
        self.device = None
        self._host_port = None
        self._heard = ticks_ms()
        self._timers = []
        self._watch = None
        self._midi_timer = None
        self._inputs = None
        self._aside = []
        self._provider = None
        self._follow = None
        self._listen = None  # the bound method subscribed, kept: each lookup makes a new one

    # -- the midiports backend ------------------------------------------------

    def available(self):
        return [midiports.PortInfo(LOCAL_ID, LABEL, midiports.OUT)]

    def open_port(self, info):
        return _Port(self)

    # -- the timers -----------------------------------------------------------

    def _app(self):
        if self.app is None:
            from appdev import App

            self.app = App.current() or App()
        return self.app

    def _every(self, ms, fn):
        return self._app().every(ms, fn)

    @staticmethod
    def _cancel(timer):
        if timer is None:
            return
        cancel = getattr(timer, "cancel", None) or getattr(timer, "deinit", None)
        if cancel is not None:
            cancel()

    # -- playing --------------------------------------------------------------

    def write(self, buf, nbytes=None):
        """MIDI bytes for the synth: the bank opens on the first, and the
        synth joins the pump. A synth with nothing to play them drops them,
        with the reason in `error`."""
        data_ = bytes(buf[:nbytes]) if nbytes is not None else bytes(buf)
        self._heard = ticks_ms()
        if self._host_port is not None:
            self._host_port.write(data_, len(data_))
            return
        if self.module is None and not self.load():
            return
        if not self.playing:
            self._play()
        self.module.feed(data_)

    feed = write

    def load(self):
        """Open the bank now, if it isn't: the module, or None with the reason in `error`."""
        if self.module is not None:
            return self.module
        choice = self.settings.get("soundfont")
        if DESKTOP and choice and str(choice).startswith(HOST):
            return None  # a computer's synth plays it; nothing to load
        try:
            from soundmodule import engine
        except ImportError as e:
            self.error = "no soundmodule here: %s" % (e,)
            return None
        places.hold(self, on_remount=self._remounted)
        path = self._choose(choice)
        if path is None:
            places.release(self)
            where = places.where_text(SOUNDFONTS)
            self.error = ("No SoundFont. Put a .sf2 in %s, or set SOUNDFONT to one." if DESKTOP else
                          "No SoundFont, so no sound. Put a .sf2 in %s.") % (where,)
            return None
        cache = self.settings.get("budget")
        try:
            module = engine.Module(RATE, CHANNELS, bank=path, cache_bytes=cache or budget())
            module.prepare()
        except Exception as e:  # noqa: BLE001 - said in error; the next note tries again
            places.release(self)
            self.error = "SoundFont %s: %s" % (path, e)
            return None
        if module.loaded is None:
            module.close()
            places.release(self)
            self.error = "SoundFont %s: %s" % (path, module.error)
            return None
        self.module, self.bank, self.error = module, path, None
        self.loads += 1
        self._heard = ticks_ms()
        self._watch = self._every(WATCH_MS, self._look)
        return module

    def _choose(self, choice):
        if choice and not str(choice).startswith(HOST):
            try:
                os.stat(choice)
                return choice
            except OSError:
                pass  # gone: the first found plays
        env = _getenv("SOUNDFONT") if DESKTOP else None
        if env:
            return env
        found = soundfonts()
        return found[0][0] if found else None

    def _play(self):
        """Join the pump: open the output and play the module into it."""
        try:
            self.out = self._open_out()
        except Exception as e:  # noqa: BLE001 - said in error
            self.error = "audio: %s" % (e,)
            return
        self.playing = True
        self._timers = [self._every(FILL_MS, self._fill), self._every(KEEP_UP_MS, self._keep_up)]
        if self._follow is None and self.registry is not None:
            self._follow = self.registry.subscribe("audio.out", self._audio_moved)

    def _open_out(self):
        from audiodev import AudioFormat

        import board_peripherals as bp

        power = getattr(bp, "audio_power", None)
        if power is not None:
            power(True, volume=CODEC_VOLUME)
        live = {"latency": "low"} if DESKTOP else {}
        if self.device is not None:
            live["device"] = self.device
        out = bp.audio_out(AudioFormat(RATE, CHANNELS, 16), **live)
        out.attach(self._app())
        module = self.module
        module.on_master = out.set_volume
        module.set_master(module.master_level if self.master is None else self.master)
        out.play(module.output)
        return out

    def _close_out(self):
        out, self.out = self.out, None
        for t in self._timers:
            self._cancel(t)
        self._timers = []
        self.playing = False
        if out is None:
            return
        if self.module is not None:
            self.master = self.module.master_level
            self.module.on_master = None
        try:
            out.stop()
        except Exception:  # noqa: BLE001 - closing it matters more
            pass
        out.detach()
        out.close()

    def _audio_moved(self, event, kind):
        try:
            from . import connections

            device = connections.device(self.registry.selected("audio.out"))
        except Exception:  # noqa: BLE001
            return
        if device == self.device:
            return
        self.device = device
        if self.playing:
            self._close_out()
            self._play()

    def _fill(self, t=None):
        module = self.module
        if module is not None:
            module.fill()

    def _keep_up(self, t=None):
        module = self.module
        if module is not None:
            module.keep_up()

    def _sounding(self):
        pool = getattr(self.module, "voice_pool", None)
        sounding = getattr(pool, "sounding", None)
        if sounding is None:
            return 0
        try:
            return sounding()
        except Exception:  # noqa: BLE001
            return 0

    def _look(self, t=None):
        quiet = ticks_diff(ticks_ms(), self._heard)
        if quiet >= DROP_MS:
            self.drop()
        elif self.playing and quiet >= QUIET_MS and not self._sounding():
            self._close_out()

    def shed(self):
        """Give back what can be given back now: the bank and the pump, while
        nothing sounds. True when something was let go. The launcher asks
        before it restarts for a low heap."""
        if self.module is None or self._sounding():
            return False
        self.drop()
        return True

    def drop(self):
        """Close the bank and let its mount go; the next note opens it again."""
        self._close_out()
        self._cancel(self._watch)
        self._watch = None
        module, self.module = self.module, None
        if self._follow is not None and self.registry is not None:
            self.registry.unsubscribe(self._follow)
            self._follow = None
        if module is not None:
            if self.master is None:
                self.master = module.master_level
            loaded = module.loaded
            module.close()
            _forget(loaded)
        self.bank = None
        places.release(self)
        gc.collect()

    def _remounted(self):
        # The card was mounted again, writable, for an app: the bank's file
        # went with the old mount. The next note opens it again.
        self.drop()

    def panic(self):
        """Every note off now."""
        if self.module is not None:
            self.module.panic()

    # -- settings ---------------------------------------------------------------

    def apply(self, now):
        """Take new settings: another SoundFont or budget closes the bank,
        off takes the endpoint off the list."""
        old, self.settings = self.settings, now
        if not now["on"]:
            unregister()
            return
        if old.get("soundfont") != now.get("soundfont") or old.get("budget") != now.get("budget"):
            self.drop()
            self._alias()
        self._midi_in()

    def _alias(self):
        """On a computer whose choice is its own synth, open that port: "Board
        synth" sends there."""
        port, self._host_port = self._host_port, None
        if port is not None:
            port.close()
        choice = self.settings.get("soundfont")
        if not (DESKTOP and choice and str(choice).startswith(HOST)):
            return
        name = choice[len(HOST):]
        backend = _host_backend()
        if backend is None:
            self.error = "no MIDI ports here for %s" % (name,)
            return
        for info in backend.available():
            if info.name == name and info.direction != midiports.IN:
                self._host_port = backend.open_port(info)
                self.error = None
                return
        self.error = "%s isn't listed now" % (name,)

    # -- MIDI in plays the synth -------------------------------------------------

    def step_aside(self, owner):
        """Stop reading MIDI in while *owner* (an app that reads it itself) runs."""
        if owner not in self._aside:
            self._aside.append(owner)
        self._midi_in()

    def step_back(self, owner):
        """*owner* is done: read MIDI in again, when it's on."""
        if owner in self._aside:
            self._aside.remove(owner)
        self._midi_in()

    def _reading(self):
        if not self.settings.get("midi_in") or self._aside or self.registry is None:
            return False
        try:
            if self.registry.pinned("midi.in") is not None:
                return False
            return bool(self.registry.selected("midi.in"))
        except (KeyError, ValueError):
            return False

    def _midi_in(self, event=None, kind=None):
        want = self._reading()
        if want and self._midi_timer is None:
            self._inputs = _Inputs(self.registry)
            self._midi_timer = self._every(MIDI_MS, self._read)
        elif not want and self._midi_timer is not None:
            self._cancel(self._midi_timer)
            self._midi_timer = None
            inputs, self._inputs = self._inputs, None
            if inputs is not None:
                inputs.close()
        elif want and self._inputs is not None:
            self._inputs.chosen()

    def _read(self, t=None):
        inputs = self._inputs
        if inputs is None:
            return
        data_ = inputs.read()
        if data_:
            try:
                from soundmodule import engine

                with engine.deferred(self.module):
                    self.write(data_)
            except ImportError:
                self.write(data_)

    # -- the list ---------------------------------------------------------------

    def _register(self):
        if _listable():
            self._provider = midi_endpoints.add_backend(self, self.registry)[1]
        if self.registry is not None:
            self._listen = self.registry.subscribe("midi.in", self._midi_in)
        self._alias()
        self._midi_in()
        return self._provider

    def _unregister(self):
        self._cancel(self._midi_timer)
        self._midi_timer = None
        if self._inputs is not None:
            self._inputs.close()
            self._inputs = None
        if self._listen is not None:
            self.registry.unsubscribe(self._listen)
            self._listen = None
        self.drop()
        if self._host_port is not None:
            self._host_port.close()
            self._host_port = None
        if self._provider is not None:
            midi_endpoints.remove_backend(self, self.registry)
            self._provider = None


class _Inputs:
    """The MIDI inputs chosen under MIDI in, read as one: a board's links and
    a computer's ports through midiports' merged input, and, while a device
    on the board's USB host port is chosen, every MIDI device there, through
    ``midiports.usb_host``."""

    def __init__(self, registry):
        self.registry = registry
        self.merged = midi_endpoints.merged_in() if midi_endpoints is not None else None
        self.hub = None
        self.chosen()

    def chosen(self):
        """Open the hub when one of its devices is chosen; close it when none is."""
        want = any(ep.provider.name == HUB_PROVIDER for ep in self.registry.selected("midi.in"))
        if want and self.hub is None:
            try:
                from midiports import usb_host

                self.hub = usb_host.all_ports()[0]
            except Exception as e:  # noqa: BLE001 - no host port here: the links still play
                print("appkit.synth: no USB host MIDI: %s" % (e,))
        elif not want and self.hub is not None:
            self.hub.close()
            self.hub = None

    def read(self):
        got = b""
        for port in (self.merged, self.hub):
            if port is None:
                continue
            try:
                if port.any():
                    more = port.read()
                    if more:
                        got += more
            except Exception as e:  # noqa: BLE001 - a link that stopped: choosing it again reopens it
                print("appkit.synth: MIDI in: %s" % (e,))
        return got

    def close(self):
        if self.hub is not None:
            self.hub.close()
            self.hub = None


def _forget(loaded):
    """Take a closed bank out of audioinstruments' cache of open banks, so
    its arena and presets go with the module."""
    if loaded is None:
        return
    sf = sys.modules.get("audioinstruments._rack.soundfont")
    opened = getattr(sf, "_OPEN", None)
    if not opened:
        return
    for key in [k for k, v in opened.items() if v is loaded]:
        del opened[key]


def _listable():
    # A browser page plays a computer's synth through Web MIDI instead, and
    # a midiports without add_backend has no list to put it on.
    return sys.platform not in BROWSERS and hasattr(midi_endpoints, "add_backend")


def register(app=None, registry=None):
    """Start the synth, once, when it's on in Settings, and list "Board synth" under MIDI out.

    The Shell calls it at start, beside `appkit.connections.register`. In a
    browser page, or without midiports, it isn't listed, and only an app
    that plays through it (midiEngine) reaches it. Returns the `Synth`, or
    None when it's off.
    """
    if _service:
        return _service[0]
    now = settings()
    if not now["on"]:
        return None
    if registry is None:
        try:
            import endpointkit

            registry = endpointkit.registry
        except ImportError:
            registry = None
    service = Synth(app, registry, now)
    service._register()
    _service.append(service)
    return service


def unregister():
    """Take "Board synth" off the list and close what it holds."""
    if _service:
        _service.pop()._unregister()


def get():
    """The running synth, or None when it's off in Settings."""
    return _service[0] if _service else register()


def shed():
    """Have the synth give back its bank when nothing sounds; True when it did."""
    return _service[0].shed() if _service else False
