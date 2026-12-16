# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Services: what the device keeps running for whatever app is open, or for none.

A service is turned on in Settings, and from then on it runs beside the apps:
the Bluetooth speaker plays a phone through Home, Clock and every app in
between. Each service has a setting (on or off, and its options), kept in the
data root's ``.services.json`` (a browser page's ``localStorage``) and read at
boot, so a restart brings it back.

The Shell calls `boot` as it starts: for the synth, then for the rest once
Connections is registered. Code that wants a service asks for it by name:

    from applibs.app import services

    speaker = services.get("btspeaker")   # None while it's off
    services.enable("btspeaker", True)    # what Settings' switch does

To add one, subclass `Service` and `register` it. A service:

- takes its timers from the App (`Service.every`), never from an app's scope,
  so switching apps leaves it alone;
- does nothing until it's needed, and gives back what it can after a quiet
  spell (`Service.shed`), which the launcher also asks for before it restarts
  for a low heap;
- says what it holds on purpose while it runs (`Service.held`: a stream's
  buffers), which the launcher's heap check doesn't count against an app;
- counts its users (`Service.use`, `Service.release`) rather than having an
  owner: an app that shows a service takes it as a user and lets go when it
  closes.
"""

import json
import sys

from . import data

#: Where the settings are kept, in the data root.
FILE = ".services.json"
#: Where they're kept in a browser page's ``localStorage``.
PAGE_KEY = "omnipython-services"

#: The services this device can run: name -> ``(module, class name)``. A
#: module is imported only when its service is on, or asked about.
KNOWN = {
    "synth": ("applibs.media.synth", "Synth"),
    "btspeaker": ("applibs.bt.btspeaker", "Speaker"),
    "secondscreen": ("applibs.app.secondscreen", "SecondScreen"),
    "btfiles": ("applibs.bt.btfiles", "FileReceiver"),
    "spotify": ("applibs.media.spotify", "Speaker"),
    "castmedia": ("applibs.media.castmedia", "CastMedia"),
    "alarms": ("applibs.time.alarms", "Alarms"),
    "hotspot": ("applibs.app.hotspot", "Hotspot"),
    "blerepl": ("applibs.bt.blerepl", "BleRepl"),
    "doorbell": ("applibs.app.linklisten", "DoorbellChime"),
    "babymonitor": ("applibs.app.linklisten", "BabyListener"),
    "walkietalkie": ("applibs.app.linklisten", "WalkieListener"),
    "handsfree": ("applibs.app.linklisten", "HandsFreeListener"),
    "videodoorbell": ("applibs.app.linklisten", "VideoDoorbellListener"),
    "videophone": ("applibs.app.linklisten", "VideophoneListener"),
    "surveillance": ("applibs.app.linklisten", "SurveillanceListener"),
}
#: The services that run until someone turns them off: the board's synth,
#: and the alarms. The rest are off until someone turns them on.
ON_BY_DEFAULT = ["synth", "alarms"]

_app = None
_settings = None  # name -> the settings saved for it, defaults left out
_running = {}  # name -> Service
_subscribers = []
_storage = None  # stands in for localStorage, in tests
_radios = {}  # radio -> [whether it was on before the first service took it, [names]]
#: The services `boot` left out, by name, with why: one whose module isn't
#: installed, or that needs a module this device doesn't have.
left_out = {}


class Service:
    """A thing the device runs beside the apps. Subclass it, set `name`,
    `title` and `defaults`, and override `start`, `stop` and the rest.

    `services.start` makes it with the App whose timers it uses, and its
    settings (`defaults`, then what was saved).

    Args:
        app: the App (``launcher.app``), or anything with ``every`` and ``after``.
        settings (dict): its settings, ``on`` among them.
    """

    #: What `services.get` and ``.services.json`` call it.
    name = ""
    #: What Settings calls it.
    title = ""
    #: The Settings page its card is on: Device, Network, Bluetooth, Sound,
    #: Second screen, Storage, USB, Assistants or Link.
    page = "Device"
    #: Its settings when nothing is saved. ``on`` is whether it runs: False,
    #: unless the service is in `ON_BY_DEFAULT`.
    defaults = {"on": False}
    #: What Settings says beside its switch: what it does, for a person.
    about = ""
    #: Its other settings that are on or off, as Settings shows them:
    #: ``(key, what it does)`` pairs, each a switch under the first.
    options = ()
    #: Its other settings that take one of a few values, as Settings shows
    #: them: ``(key, what it does, ((value, label), ...))``, each a list
    #: to pick from under the switches.
    choices = ()

    def __init__(self, app, settings):
        self.app = app
        self.settings = settings
        #: Who uses it now: an app's name, or a word of the service's own.
        self.users = []
        #: True between `start` and `stop`.
        self.running = False
        #: Bytes of heap it holds on purpose now, and gives back when it
        #: stops: the launcher's heap check moves its line by them, so a
        #: stream that takes megabytes doesn't restart the device.
        self.held = 0
        self._timers = []
        self._listeners = []

    @classmethod
    def available(cls):
        """Whether this device can run it at all: False hides it in Settings."""
        return True

    def start(self):
        """Start: list its endpoints, and whatever it needs at once."""
        self.running = True

    def stop(self):
        """Stop and give everything back. Its timers end here."""
        self.running = False
        for t in self._timers:
            t.deinit()
        self._timers = []
        self._listeners = []

    def shed(self):
        """Give back what it can now, without stopping. Returns True when
        it freed something. The launcher asks before restarting for a low
        heap."""
        return False

    def changed(self, key, value):
        """One of its settings changed while it runs."""

    # -- users ---------------------------------------------------------------

    def use(self, user):
        """Count *user* (an app's name) as using it; returns the service."""
        if user not in self.users:
            self.users.append(user)
        return self

    def release(self, user):
        """*user* is done with it. Its listeners go with it."""
        self.users = [u for u in self.users if u != user]
        self._listeners = [entry for entry in self._listeners if entry[0] != user]

    # -- listeners -----------------------------------------------------------

    def listen(self, user, callback):
        """Call ``callback(event, value)`` when something changes; *user* is
        whose it is, and `release` drops it."""
        self._listeners.append((user, callback))

    def tell(self, event, value=None):
        """Call every listener with *event* and *value*."""
        for entry in list(self._listeners):
            entry[1](event, value)

    # -- timers --------------------------------------------------------------

    def every(self, ms, callback):
        """A timer on the App calling ``callback(timer)`` every *ms*, ended by `stop`."""
        self._timers = [t for t in self._timers if t.running]
        t = self.app.every(ms, callback)
        self._timers.append(t)
        return t

    def after(self, ms, callback):
        """A one-shot timer on the App, ended by `stop` if it hasn't fired."""
        self._timers = [t for t in self._timers if t.running]
        make = getattr(self.app, "after", None)
        if make is None:
            import multimer

            t = multimer.after(int(ms), callback)
        else:
            t = make(ms, callback)
        self._timers.append(t)
        return t

    # -- settings ------------------------------------------------------------

    def set(self, key, value):
        """Change one of its settings, save it, and act on it."""
        set_setting(self.name, key, value)


# -- the module --------------------------------------------------------------


def register(name, module, cls="Service", on=False):
    """Let the device run a service of your own: *module*'s class *cls*,
    under *name*, running until it's turned off when *on*. Call it before
    `boot`."""
    KNOWN[name] = (module, cls)
    if on and name not in ON_BY_DEFAULT:
        ON_BY_DEFAULT.append(name)


def boot(app, storage=None, names=None):
    """Start every service whose setting is on. The Shell calls it once.

    Args:
        app: the App the services' timers run on (``launcher.app``).
        storage: stands in for a page's ``localStorage``.
        names: start only these, when they're on; the rest wait for the
            next call. The Shell starts the synth before Connections lists
            the board's links, so it's first under MIDI out.

    A service that's on but whose module isn't installed is left out
    without a word, as the launcher leaves out an app that isn't there. One
    that's installed but needs a module this device lacks is left out with
    a line saying what it needs. Both are kept in `left_out`, and later
    calls don't try them again.

    Returns:
        list: the names started.
    """
    global _app, _storage
    _app = app
    if storage is not None:
        _storage = storage
    if _settings is None or names is None:
        _load()
    started = []
    for name in KNOWN:
        if names is not None and name not in names:
            continue
        if name in _running or name in left_out:
            continue
        # Only a saved "on", or one of ON_BY_DEFAULT with nothing saved,
        # starts one, and a service that's off isn't even imported.
        if _settings.get(name, {}).get("on", name in ON_BY_DEFAULT):
            try:
                start(name)
            except ImportError as exc:
                _leave_out(name, exc)
                continue
            except Exception as exc:  # noqa: BLE001 - one service can't keep the others off
                _say("%s didn't start: %s" % (name, exc))
                continue
            started.append(name)
    return started


def _leave_out(name, exc):
    # A board with a small filesystem leaves services out, as it leaves
    # apps out: one that isn't installed isn't worth a line at each boot.
    # One that is installed but needs what isn't says what it needs, once.
    missing = getattr(exc, "name", None)
    if not missing:
        parts = str(exc).split("'")  # MicroPython: no module named 'x'
        missing = parts[1] if len(parts) > 2 else None
    if missing == KNOWN[name][0]:
        left_out[name] = "it isn't installed"
        return
    left_out[name] = "it needs %s" % (missing or exc)
    _say("%s is left out: %s" % (name, left_out[name]))


def _say(msg):
    print("applibs.app.services: " + msg)


def ready():
    """Whether `boot` has run, so a service can start."""
    return _app is not None


def known():
    """The names of the services this device can run, in Settings' order."""
    return [name for name in KNOWN if available(name)]


def service_class(name):
    """The `Service` class for *name*, imported now.

    Raises:
        KeyError: no such service.
        ImportError: its module can't load here.
    """
    module, cls = KNOWN[name]
    __import__(module)
    return getattr(sys.modules[module], cls)


def available(name):
    """Whether this device can run *name*."""
    try:
        return service_class(name).available()
    except (KeyError, ImportError):
        return False


def settings(name):
    """*name*'s settings: its defaults, then what was saved."""
    if _settings is None:
        _load()
    out = {"on": name in ON_BY_DEFAULT}
    try:
        out.update(service_class(name).defaults)
    except (KeyError, ImportError):
        pass
    out.update(_settings.get(name, {}))
    return out


def enabled(name):
    """Whether *name* is on."""
    return bool(settings(name).get("on"))


def get(name):
    """The running service *name*, or None while it's off."""
    return _running.get(name)


def enable(name, on=True):
    """Turn *name* on or off, save that, and start or stop it. Returns the
    running service, or None."""
    set_setting(name, "on", bool(on))
    return _running.get(name)


def set_setting(name, key, value):
    """Save one of *name*'s settings and act on it: ``on`` starts or stops
    the service, anything else goes to its `Service.changed`.

    Raises:
        OSError: turning it on failed (the message says why); it stays off,
            and its setting with it.
    """
    if _settings is None:
        _load()
    if key == "on" and value and name not in _running:
        start(name)
    saved = _settings.setdefault(name, {})
    try:
        default = service_class(name).defaults.get(key)
    except (KeyError, ImportError):
        default = None
    if value == default:
        saved.pop(key, None)
    else:
        saved[key] = value
    if not saved:
        del _settings[name]
    _save()
    if key == "on":
        if not value:
            stop(name)
        _tell(name)
        return
    svc = _running.get(name)
    if svc is not None:
        svc.settings[key] = value
        svc.changed(key, value)
    _tell(name)


def start(name):
    """Start *name* now, whatever its setting. Returns the service.

    Raises:
        RuntimeError: `boot` hasn't run.
        OSError: it can't run now; what it took is given back.
    """
    svc = _running.get(name)
    if svc is not None:
        return svc
    if _app is None:
        raise RuntimeError("applibs.app.services: boot() hasn't run: there's no App for its timers")
    svc = service_class(name)(_app, settings(name))
    try:
        svc.start()
    except BaseException:
        svc.stop()
        raise
    _running[name] = svc
    return svc


def stop(name):
    """Stop *name* if it runs."""
    svc = _running.pop(name, None)
    if svc is not None:
        svc.stop()


def take_radio(radio, user, was_on):
    """Count the service *user* among those using *radio* (``"bluetooth"``).
    *was_on* is whether the radio was on before this service turned it on;
    only the first service's answer is kept, so the radio goes back to how
    it was found when the last one lets go (`give_radio`)."""
    entry = _radios.get(radio)
    if entry is None:
        _radios[radio] = entry = [bool(was_on), []]
    if user not in entry[1]:
        entry[1].append(user)


def give_radio(radio, user, was_on=True):
    """The service *user* is done with *radio*. Returns True when the caller
    should turn the radio off: no other service uses it, and it was off
    before the first one took it. A service that never took it (one that
    failed as it started) gets ``not was_on``."""
    entry = _radios.get(radio)
    if entry is None:
        return not was_on
    entry[1] = [u for u in entry[1] if u != user]
    if entry[1]:
        return False
    del _radios[radio]
    return not entry[0]


def shed():
    """Ask every running service to give back what it can. Returns True when
    any freed something."""
    freed = False
    for svc in list(_running.values()):
        try:
            freed = svc.shed() or freed
        except Exception as exc:  # noqa: BLE001
            print("applibs.app.services: %s couldn't shed: %s" % (svc.name, exc))
    return freed


def held():
    """Bytes of heap the running services hold on purpose (`Service.held`)."""
    total = 0
    for svc in list(_running.values()):
        total += svc.held or 0
    return total


def subscribe(callback):
    """Call ``callback(name)`` when a service turns on or off, or a setting
    changes. Returns *callback*, for `unsubscribe`."""
    _subscribers.append(callback)
    return callback


def unsubscribe(callback):
    """Stop calling *callback*."""
    while callback in _subscribers:
        _subscribers.remove(callback)


def _tell(name):
    for callback in list(_subscribers):
        callback(name)


def _page_storage():
    if _storage is not None:
        return _storage
    if sys.platform not in ("emscripten", "webassembly"):
        return None
    try:
        import js

        return js.localStorage
    except Exception:  # noqa: BLE001 - no js, or storage refused
        return None


def _path():
    root = data.root()
    data.makedirs(root)
    return data.join(root, FILE)


def _load():
    global _settings
    _settings = {}
    storage = _page_storage()
    try:
        if storage is not None:
            text = storage.getItem(PAGE_KEY) or "{}"
        else:
            with open(_path()) as f:
                text = f.read()
    except OSError:
        return
    try:
        kept = json.loads(text)
    except ValueError:
        print("applibs.app.services: %s isn't JSON; every service starts off" % FILE)
        return
    if isinstance(kept, dict):
        _settings = {k: v for k, v in kept.items() if isinstance(v, dict)}


def _save():
    text = json.dumps(_settings)
    storage = _page_storage()
    try:
        if storage is not None:
            storage.setItem(PAGE_KEY, text)
            return
        with open(_path(), "w") as f:
            f.write(text)
    except Exception as exc:  # noqa: BLE001 - the service still runs; the choice isn't kept
        print("applibs.app.services: couldn't keep the settings: %s" % exc)


def _reset():
    """Forget everything, for tests: stops every service."""
    global _app, _settings, _storage
    for name in list(_running):
        stop(name)
    _app = None
    _settings = None
    _storage = None
    _subscribers[:] = []
    _radios.clear()
    left_out.clear()
