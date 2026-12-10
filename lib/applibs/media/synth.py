# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The device's own General MIDI synth, "Board synth" under MIDI out, there for every app.

Turned on in Settings (it's on until turned off), the synth is listed under
MIDI out in Connections as ``synth:board``, and any app that writes MIDI
through ``midiports.endpoints.fan_out()`` plays it once it's chosen: MIDI
Controller's pads, a sequencer, a script. It keeps playing whichever app is
open, and it costs nothing until the first note::

    from applibs.app import synth

    synth.get()                           # the running synth; the Shell starts it
    endpointkit.select("midi.out", "synth:board")
    out = midiports.endpoints.fan_out()
    out.write(b"\\x90\\x3c\\x64")          # middle C: the bank loads, then it sounds

The first note opens the SoundFont chosen in Settings, or the first ``.sf2``
where `applibs.app.places` keeps ``soundfonts``. The synth holds the card or USB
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
it with no app open, read every `MIDI_MS`. The bank and the output open as
soon as a device chosen there connects, so its first note doesn't wait for
them. An input whose link stops with an error is said once on the console,
left alone, and opened again every `RETRY_MS`, so a controller that comes
back plays again; the others keep playing meanwhile. An app that reads MIDI
in itself pins ``midi.in`` while it runs, and the synth leaves the inputs to
it until the pin goes.

It's one of `applibs.app.services`: the Shell starts it, its timers run on the
App, and the launcher asks it to `shed` before a restart for a low heap. Its
settings are kept in ``.services.json`` in the data root, under ``"synth"``:
``on``, ``soundfont`` (a path, ``"host:<port name>"`` for a computer's synth,
or None for the first found), ``budget`` (bytes, or None for the board's
own) and ``midi_in``.
"""

import gc
import os
import sys

from multimer import ticks_diff, ticks_ms

from applibs.app import data, places, services

try:
    import midiports
    from endpointkit import CONNECTED
    from midiports import endpoints as midi_endpoints
except ImportError:  # no midiports: nothing to list the synth under
    midiports = midi_endpoints = CONNECTED = None

#: This service's name in `applibs.app.services`, and its key in ``.services.json``.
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
#: While no chosen MIDI input's device is reached, how often the synth asks
#: endpointkit for news itself, so the bank opens as one connects.
LINK_MS = 100
#: How long a chosen MIDI input whose link stopped is left before the synth
#: opens it again, as choosing it again would.
RETRY_MS = 2000
#: The names a computer's own General MIDI synth is listed under.
HOST_SYNTHS = ("General MIDI Synth", "Microsoft GS Wavetable Synth", "FluidSynth", "TiMidity")
#: The prefix of a ``soundfont`` setting that names a computer's synth.
HOST = "host:"
SOUNDFONTS = "soundfonts"
#: The provider ``usbdev.host.endpoints`` lists the hub's MIDI devices under.
HUB_PROVIDER = "usb-midi-in"
BROWSERS = ("webassembly", "emscripten")
#: A computer rather than a board: applibs.app.data's test.
DESKTOP = data.desktop()

DEFAULTS = {"on": True, "soundfont": None, "budget": None, "midi_in": True}
#: The registry it lists "Board synth" in: endpointkit's own when None.
REGISTRY = None


def _getenv(name):
    fn = getattr(os, "getenv", None)
    return fn(name) if fn is not None else None


def settings():
    """The synth's settings: `DEFAULTS` with what's kept laid over them."""
    return services.settings(KEY)


def _boot():
    # Settings or an app reached the synth before the Shell started the
    # services (a desktop running one app): start them on the App there is.
    if not services.ready():
        from appdev import App

        services.boot(App.current() or App(), names=(KEY,))


def save(changes):
    """Keep *changes* (a dict of settings) and apply them to the running synth.

    Turning it off takes "Board synth" off the list; on lists it again.
    Returns the settings now.
    """
    if changes.get("on"):
        _boot()
    for key in changes:
        services.set_setting(KEY, key, changes[key])
    return settings()


def soundfonts():
    """``[(path, bytes)]``: every ``.sf2`` where `applibs.app.places` keeps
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


class _Backend:
    """The midiports backend "Board synth" is listed by: one port, opened
    onto the synth."""

    DIRECTIONS = ("out",)
    NAMES = {"out": KEY}
    LOCAL_IDS = True

    def __init__(self, synth):
        self.synth = synth

    def available(self):
        return [midiports.PortInfo(LOCAL_ID, LABEL, midiports.OUT)]

    def open_port(self, info):
        return _Port(self.synth)


class Synth(services.Service):
    """The synth service, and the midiports backend "Board synth" is listed by.

    `applibs.app.services` makes and starts it; `get` hands back the one running.
    An app that plays through it (midiEngine) takes the module with `load`
    and feeds it with `feed`; an app that writes MIDI just chooses
    ``synth:board``.

    Attributes:
        module: the ``soundmodule.engine.Module`` while the bank is open, else None.
        bank (str or None): the path of the bank open now.
        error (str or None): why the last note had nothing to play it.
        playing (bool): True while it's in the audio pump.
        loads (int): how many times the bank was opened.
    """

    name = KEY
    title = "Synth"
    page = "Sound"
    defaults = DEFAULTS
    about = "The board plays MIDI itself: Board synth under MIDI out, whatever app is open."

    def __init__(self, app, settings_now):
        services.Service.__init__(self, app, settings_now)
        self.registry = None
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
        self._sound_timers = []
        self._watch = None
        self._midi_timer = None
        self._inputs = None
        self._reads = 0
        self._asked = {}  # provider name -> the poll error said last
        self._aside = []
        self._provider = None
        self._backend = _Backend(self)
        self._follow = None
        self._listen = None  # the bound method subscribed, kept: each lookup makes a new one

    # -- the service ------------------------------------------------------------

    def start(self):
        """List "Board synth" and follow MIDI in; nothing loads yet."""
        services.Service.start(self)
        if self.registry is None:
            self.registry = REGISTRY
        if self.registry is None:
            try:
                import endpointkit

                self.registry = endpointkit.registry
            except ImportError:
                pass
        self._register()

    def stop(self):
        """Take "Board synth" off the list and close what it holds."""
        self._unregister()
        services.Service.stop(self)

    def changed(self, key, value):
        """Another SoundFont or budget closes the bank; MIDI in follows its switch."""
        if key in ("soundfont", "budget"):
            self.drop()
            self._alias()
        self._midi_in()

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
        self._watch = self.every(WATCH_MS, self._look)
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
        self._sound_timers = [self.every(FILL_MS, self._fill), self.every(KEEP_UP_MS, self._keep_up)]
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
        out.attach(self.app)
        module = self.module
        module.on_master = out.set_volume
        module.set_master(module.master_level if self.master is None else self.master)
        out.play(module.output)
        return out

    def _close_out(self):
        out, self.out = self.out, None
        for t in self._sound_timers:
            self._cancel(t)
        self._sound_timers = []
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
            from applibs.app import connections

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
            self._midi_timer = self.every(MIDI_MS, self._read)
        elif not want and self._midi_timer is not None:
            self._cancel(self._midi_timer)
            self._midi_timer = None
            inputs, self._inputs = self._inputs, None
            if inputs is not None:
                inputs.close()
        elif want and self._inputs is not None:
            self._inputs.chosen()
        if want and self.module is None and self._linked() and self.load() is not None:
            # A controller just connected: open the bank and the output now,
            # which take seconds, rather than on its first note, which would
            # wait for them. With nothing played, `_look` closes the output again.
            self._play()

    def _linked(self):
        """Whether a chosen MIDI input's device is connected."""
        try:
            return any(ep.state == CONNECTED for ep in self.registry.selected("midi.in"))
        except (KeyError, ValueError):
            return False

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
        elif self.module is None:
            self._ask()

    def _ask(self):
        # A device connecting is news at endpointkit's next poll, which a
        # status bar makes once a second, and an app with no bar may not make
        # at all. Until a chosen one is reached, ask its provider every
        # LINK_MS, and only it: a whole poll asks every provider of every
        # kind, which takes tens of milliseconds on a board. With news, scan
        # MIDI in again, which comes back through `_midi_in` and opens the bank.
        self._reads += 1
        if self._reads * MIDI_MS < LINK_MS:
            return
        self._reads = 0
        try:
            chosen = self.registry.selected("midi.in")
        except (KeyError, ValueError):
            return
        if any(ep.state == CONNECTED for ep in chosen):
            return
        news = False
        for provider in {ep.provider for ep in chosen}:
            try:
                news = provider.poll() is not None or news
            except Exception as e:  # noqa: BLE001 - said once; the next ask tries again
                text = str(e) or e.__class__.__name__
                if self._asked.get(provider.name) != text:
                    self._asked[provider.name] = text
                    print("applibs.media.synth: MIDI in %s: %s" % (provider.name, text))
            else:
                self._asked.pop(provider.name, None)
        if news:
            self.registry.refresh("midi.in")

    # -- the list ---------------------------------------------------------------

    def _register(self):
        if _listable():
            self._provider = midi_endpoints.add_backend(self._backend, self.registry)[1]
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
            midi_endpoints.remove_backend(self._backend, self.registry)
            self._provider = None


class _Inputs:
    """The MIDI inputs chosen under MIDI in, read as one: a board's links and
    a computer's ports through midiports' providers, and, while a device on
    the board's USB host port is chosen, every MIDI device there, through
    ``midiports.usb_host``.

    Each port is read on its own, so one whose link stopped doesn't keep
    the others from playing. A port that raises has stopped: its error is
    said once, it isn't read, and after `RETRY_MS` it's opened again, as
    choosing it again would. The error is said again only once the input
    has worked in between, or says something else.
    """

    #: The key the USB host port's errors are kept under.
    HUB = "usb-host"

    def __init__(self, registry):
        self.registry = registry
        merged = midi_endpoints.merged_in() if midi_endpoints is not None else None
        self.providers = merged.providers if merged is not None else []
        self.hub = None
        self.stopped = {}  # endpoint id (or HUB) -> when it stopped
        self.said = {}  # endpoint id (or HUB) -> the error said last
        self.chosen()

    def chosen(self):
        """Open the hub when one of its devices is chosen; close it when none is.

        Forgets what was said of an input that's no longer chosen, or whose
        device is reached again, so its next stop is said."""
        selected = self.registry.selected("midi.in")
        want = any(ep.provider.name == HUB_PROVIDER for ep in selected)
        if want and self.hub is None:
            try:
                from midiports import usb_host

                self.hub = usb_host.all_ports()[0]
            except Exception as e:  # noqa: BLE001 - no host port here: the links still play
                print("applibs.media.synth: no USB host MIDI: %s" % (e,))
        elif not want and self.hub is not None:
            self.hub.close()
            self.hub = None
            self.said.pop(self.HUB, None)
            self.stopped.pop(self.HUB, None)
        working = [ep.id for ep in selected if ep.state == CONNECTED]
        ids = [ep.id for ep in selected]
        for key in list(self.said):
            if key in working or (key != self.HUB and key not in ids):
                del self.said[key]
                self.stopped.pop(key, None)

    def read(self):
        got = b""
        for provider in self.providers:
            for local, port in list(provider.open.items()):
                got += self._take("%s:%s" % (provider.name, local), port)
        if self.hub is not None:
            got += self._take(self.HUB, self.hub)
        if self.stopped:
            self._retry()
        return got

    def _take(self, key, port):
        if key in self.stopped:
            return b""  # stopped: left until it's opened again
        try:
            if not hasattr(port, "any") or port.any():
                more = port.read()
                if more:
                    self.said.pop(key, None)
                    return more
        except Exception as e:  # noqa: BLE001 - a link that stopped: said once, opened again later
            self._stop(key, e)
        return b""

    def _stop(self, key, e):
        self.stopped[key] = ticks_ms()
        text = str(e) or e.__class__.__name__
        if self.said.get(key) != text:
            self.said[key] = text
            print("applibs.media.synth: MIDI in %s stopped: %s (opened again every %d s)" % (key, text, RETRY_MS // 1000))

    def _retry(self):
        now = ticks_ms()
        selection = self.registry.selection("midi.in")
        for key in list(self.stopped):
            if ticks_diff(now, self.stopped[key]) < RETRY_MS:
                continue
            del self.stopped[key]
            ep = self.registry.find(key) if key in selection else None
            if ep is None:
                continue  # the hub, or one no longer chosen: read it again
            try:
                ep.provider.apply(ep, False)
                ep.provider.apply(ep, True)
            except Exception as e:  # noqa: BLE001 - still stopped; tried again later
                self._stop(key, e)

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


def get():
    """The running synth, or None when it's off in Settings."""
    svc = services.get(KEY)
    if svc is None and services.enabled(KEY):
        _boot()
        svc = services.start(KEY)
    return svc
