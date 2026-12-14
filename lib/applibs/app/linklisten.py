# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The listening side of two Link modes, kept running whatever app is open.

**Doorbell chime** (``doorbell``) is the house side of Doorbell. Press the
door's button and the house chimes, and what the visitor says plays after
it, while the house shows Home, Clock or any other app. The bar shows that
someone's at the door; open Link in Doorbell mode to answer.

**Baby monitor listener** (``babymonitor``) is the listener side of Baby
monitor. It finds the monitor by name, and plays every sound the room makes,
whatever app is open. The bar shows "Sound" while one plays.

Turn either on in Settings, on the Link page, where the same card sets the
names and the port the app uses (`applibs.app.linkapps`). Each keeps running
across a restart: the setting is kept by `applibs.app.services`.

Neither holds the speaker while it's quiet: it opens for a chime or a sound
and closes once that has played, so other apps' sound goes on between. When
its mode opens, the service steps aside and the app takes the network
port, and it comes back when the mode closes.
"""

import math

from multimer import ticks_diff, ticks_ms

from . import linkapps, services

RATE = 16000  # samples a second, as the apps send
TICK_MS = 10  # how often it moves the sound along
LOOK_MS = 3000  # how often the listener looks for the monitor while it isn't connected
#: How long the bar says someone's at the door after a ring, in milliseconds.
SHOW_MS = 30000


def chime(rate=RATE):
    """Two falling notes that fade, as 16-bit mono PCM: the doorbell's chime.
    It peaks about 11 dB below full scale."""
    pcm = bytearray()
    for freq, seconds in ((660, 0.35), (520, 0.6)):
        count = int(rate * seconds)
        for n in range(count):
            level = int(9000 * (1 - n / count) * math.sin(2 * math.pi * freq * n / rate))
            pcm += (level & 0xFFFF).to_bytes(2, "little")
    return bytes(pcm)


def _medialink():
    try:
        import medialink
    except ImportError:
        return None
    return medialink


def _sound_out():
    """Whether this device has a sound output boarddev reaches."""
    try:
        import boarddev
    except ImportError:
        return False
    return hasattr(boarddev, "pcm_out")


def _device():
    """The sound device a computer opens for the output chosen in
    Connections, or None: the default, or a board, whose output follows the
    choice itself."""
    try:
        import endpointkit
    except ImportError:
        return None
    for ep in endpointkit.registry.selected("audio.out"):
        return ep.caps.get("device")
    return None


# A board runs one mDNS server, so both listeners share one finder; the last
# to stop ends it. A house that stops while the baby monitor's listener runs
# stays advertised until that stops too, and a door that finds it rings no one.
_finder = None
_finder_users = 0


def _share_finder(medialink):
    global _finder, _finder_users
    if _finder is None:
        _finder = medialink.Network()
    _finder_users += 1
    return _finder


def _drop_finder():
    global _finder, _finder_users
    _finder_users -= 1
    if _finder_users <= 0:
        finder, _finder, _finder_users = _finder, None, 0
        finder.deinit()


class _Listener(services.Service):
    """What both have in common: a medialink link on the app's port, an
    intercom that only plays, and a tick that moves the sound along."""

    page = "Link"
    #: The Link mode whose listening side this is.
    app_name = ""

    @classmethod
    def available(cls):
        return _medialink() is not None and _sound_out()

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        self.link = None
        self.intercom = None
        self.finder = None
        self._finder_pending = False
        self.setup = None
        #: Why it isn't listening, while it isn't: its mode has the port, or
        #: the port couldn't be opened.
        self.paused = None
        self._tick = None

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self.setup = linkapps.config(self.app_name)
        self._open()

    def stop(self):
        self._close()
        services.Service.stop(self)

    def _open(self):
        medialink = _medialink()
        import boarddev
        from audiodev import AudioFormat

        port = self.setup["port"]
        try:
            self.link = medialink.Link(medialink.UDPTransport(port), retries=2)
        except Exception as exc:  # noqa: BLE001 - the switch says why
            raise OSError("port %d isn't free: %s" % (port, exc))
        device = _device()
        speaker = boarddev.pcm_out(AudioFormat(RATE, 1, 16), latency="low",
                                   **({} if device is None else {"device": device}))
        self.intercom = medialink.Intercom(self.link, None, speaker)
        self.paused = None
        self._finder_pending = bool(linkapps._closing_finders)
        if not self._finder_pending:
            self._open_finder(medialink)
        self._tick = self.every(TICK_MS, self._step)

    def _open_finder(self, medialink):
        self._finder_pending = False
        try:
            self.finder = _share_finder(medialink)
        except Exception as exc:  # noqa: BLE001 - an address in Settings still reaches it
            print("applibs.app.linklisten: no name search here: %s" % (exc,))
            return
        self._opened()

    def _close(self):
        self._finder_pending = False
        if self._tick is not None:
            self._tick.deinit()
            self._tick = None
        intercom, self.intercom = self.intercom, None
        if intercom is not None:
            intercom.close()
        link, self.link = self.link, None
        if link is not None:
            link.close()
        finder, self.finder = self.finder, None
        if finder is not None:
            _drop_finder()

    def _opened(self):
        """The finder is ready to use."""

    def _step(self, _timer=None):
        try:
            if self._finder_pending and not linkapps._closing_finders:
                self._open_finder(_medialink())
            self._heard()
            self.intercom.service()
        except Exception as exc:  # noqa: BLE001 - one bad packet can't stop it
            print("applibs.app.linklisten: %s: %s" % (self.name, exc))

    def _heard(self):
        """What came on the link, before the sound moves."""

    def listening(self):
        """Whether it's listening now: running, and not stepped aside for
        its app or stopped by a port it couldn't open."""
        return self.running and self.link is not None

    @property
    def stats(self):
        """The intercom's counts: ``played``, ``underruns``, ``spurts``,
        ``latency_ms``, ``overflow``, ``trimmed``; empty while paused."""
        return dict(self.intercom.stats) if self.intercom is not None else {}

    # -- its own app ---------------------------------------------------------

    def use(self, user):
        """Its own app opening takes the port: the service steps aside."""
        services.Service.use(self, user)
        if user == self.app_name and self.running and self.link is not None:
            self._close()
            self.paused = "%s is open" % linkapps.title(self.app_name)
        return self

    def release(self, user):
        """Its own app closing gives the port back: the service listens again."""
        services.Service.release(self, user)
        if user == self.app_name and self.running and self.link is None:
            self.setup = linkapps.config(self.app_name)
            try:
                self._open()
            except Exception as exc:  # noqa: BLE001 - says why on its card
                self.paused = str(exc)
                print("applibs.app.linklisten: %s didn't come back: %s" % (self.name, exc))

    def shed(self):
        """Give back the speaker if a sound has finished with it."""
        if self.intercom is None or self.link.floor != _medialink().IDLE:
            return False
        speaker = self.intercom.speaker
        if getattr(speaker, "is_open", False):
            speaker.close()
            return True
        return False

    def restart(self):
        """Start again with the names and port kept now."""
        if self.running and self.link is not None:
            self._close()
            self.setup = linkapps.config(self.app_name)
            self._open()


class DoorbellChime(_Listener):
    """Doorbell's house side, as a service: the chime and the visitor."""

    name = "doorbell"
    title = "Doorbell chime"
    app_name = "medialink_doorbell"
    about = "Chime when the door rings, with any app open, and play what the visitor says."

    def __init__(self, app, settings):
        _Listener.__init__(self, app, settings)
        #: How many rings it has chimed for since it started.
        self.rings = 0
        self._rang = None
        self._chime = None

    def _opened(self):
        self.finder.advertise(self.setup["house"], self.setup["port"])

    def _heard(self):
        for event in self.link.events():
            if event == b"ring":
                self.rings += 1
                self._rang = ticks_ms()
                if self._chime is None:
                    self._chime = chime()
                self.intercom.play(self._chime)
                self.tell("ring", self.rings)

    def shed(self):
        freed = self._chime is not None
        self._chime = None
        return _Listener.shed(self) or freed

    def notice(self):
        """``(icon, text)`` for the bar for a while after a ring, else None."""
        if self._rang is None or ticks_diff(ticks_ms(), self._rang) >= SHOW_MS:
            return None
        return "doorbell", "Someone's at the door"


class BabyListener(_Listener):
    """Baby monitor's listener side, as a service."""

    name = "babymonitor"
    title = "Baby monitor listener"
    app_name = "medialink_baby_monitor"
    about = "Play every sound the baby monitor hears, with any app open."

    def __init__(self, app, settings):
        _Listener.__init__(self, app, settings)
        self._looked = None
        self._searching = False

    def _heard(self):
        if self.link.alive:
            return
        now = ticks_ms()
        if self._looked is not None and ticks_diff(now, self._looked) < LOOK_MS:
            return
        address = self.setup["peer_address"]
        if self._finder_pending and not address:
            return
        self._looked = now
        if address:
            self._connect([(self.setup["name"], address)])
        elif self.finder is not None and not self._searching:
            from .worker import shared

            self._searching = True
            finder, name, link = self.finder, self.setup["name"], self.link

            def found(value, error):
                if self.link is link:
                    self._found(value, error)

            shared().submit(lambda: finder.find(name, timeout=1), found, key="babymonitor-find", owner=self)

    def _close(self):
        if self._searching:
            from .worker import shared

            shared().cancel(self)
            self._searching = False
        _Listener._close(self)

    def _found(self, value, error):
        self._searching = False
        if error is not None:
            print("applibs.app.linklisten: looking for the monitor: %s" % (error,))
        elif self.link is not None:
            self._connect(value)

    def _connect(self, peers):
        medialink = _medialink()
        for _name, address in peers:
            try:
                self.link.connect(address)
            except medialink.PeerUnreachable:
                pass

    def sound(self):
        """Whether the monitor's sound is playing now."""
        medialink = _medialink()
        return self.link is not None and self.link.floor == medialink.LISTENING

    def notice(self):
        """``(icon, text)`` for the bar while the room's sound plays, else None."""
        if not self.sound():
            return None
        return "child_care", "Sound"
