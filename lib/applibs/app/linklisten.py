# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Listen for Link activity while another app is open.

Turn each listener on in Settings, on the Link page. Doorbell plays the
chime and visitor, Baby monitor plays the room, and Walkie-talkie and Hands
free play incoming speech. The video modes show an alert in the status bar.
Tap a Link alert to open its mode.

A listener opens the speaker only when it has sound to play. When its mode
opens, the listener gives up its devices and, for an active alert, passes on
the live link. Listening resumes when the mode closes.
"""

import math

import multimer
from multimer import ticks_diff, ticks_ms

from . import linkapps, services
from .worker import shared as _worker

RATE = 16000  # samples a second, as the apps send
TICK_MS = 10  # how often it moves the sound along
LOOK_MS = 3000  # how often a listener looks for its sender
#: How long a Link alert stays visible after activity, in milliseconds.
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


# A board runs one mDNS server, so listeners share one Network finder.
# Independent SSDP advertisements can coexist with that finder.
_finder = None
_finder_users = []
_finder_searches = []
_mode_has_discovery = False


def _share_finder(medialink):
    global _finder
    if _finder is None:
        _finder = medialink.Network()
    return _finder


def _drop_finder():
    global _finder
    if _finder_users:
        return
    finder, _finder = _finder, None
    if finder not in _finder_searches:
        finder.deinit()
        return

    def close():
        try:
            finder.deinit()
        except Exception as exc:
            print("applibs.app.linklisten: couldn't close name search:", exc)
        finally:
            linkapps._closing_finders.remove(finder)

    # The shared worker will close it after any search still using it.
    linkapps._closing_finders.append(finder)
    _worker().submit(close)


def _suspend_discovery():
    global _mode_has_discovery
    _mode_has_discovery = True
    for listener in list(_finder_users):
        listener._finder_pending = True
        listener._close_finder()


def _resume_discovery():
    global _mode_has_discovery
    _mode_has_discovery = False


def _discovery_busy():
    return _mode_has_discovery or bool(linkapps._closing_finders)


class _Listener(services.Service):
    """A medialink link on the mode's port, with optional playback."""

    page = "Link"
    #: The Link mode whose listening side this is.
    app_name = ""
    plays_audio = True
    side = None
    side_label = None

    @classmethod
    def available(cls):
        return _medialink() is not None and (not cls.plays_audio or _sound_out())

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
        self._alerted = None

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self.setup = linkapps.config(self.app_name)
        self._open()

    def stop(self):
        self._close()
        services.Service.stop(self)

    def _open(self):
        if self.side and self.setup.get("side") != self.side:
            raise ValueError("Set This is to %s and save before listening." % self.side_label)

        medialink = _medialink()
        port = self.setup["port"]
        for name in linkapps.LISTENERS.values():
            other = services.get(name)
            if other is not None and other.link is not None and other.setup["port"] == port:
                raise OSError("Port %d is in use by %s. Choose a different port." % (port, other.title))
        transport = None
        try:
            # A desktop timer signal can interrupt the native socket bind.
            with getattr(multimer, "uninterrupted", multimer.hold)():
                transport = medialink.UDPTransport(port)
                self.link = medialink.Link(transport, retries=2)
        except Exception as exc:  # noqa: BLE001 - the switch says why
            if transport is not None:
                transport.close()
            raise OSError("port %d isn't free: %s" % (port, exc))
        if self.plays_audio:
            import boarddev
            from audiodev import AudioFormat

            device = _device()
            speaker = boarddev.pcm_out(AudioFormat(RATE, 1, 16), latency="low",
                                       **({} if device is None else {"device": device}))
            self.intercom = medialink.Intercom(self.link, None, speaker)
        self.paused = None
        self._finder_pending = _discovery_busy()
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
        _finder_users.append(self)
        self._opened()

    def _close(self):
        self._finder_pending = False
        self._alerted = None
        if self._tick is not None:
            self._tick.deinit()
            self._timers.remove(self._tick)
            self._tick = None
        intercom, self.intercom = self.intercom, None
        if intercom is not None:
            intercom.close()
        link, self.link = self.link, None
        if link is not None:
            link.close()
        self._close_finder()

    def _close_finder(self):
        if self.finder is not None:
            self.finder = None
            _finder_users.remove(self)
            _drop_finder()

    def _opened(self):
        """The finder is ready to use."""

    def _step(self, _timer=None):
        try:
            if self._finder_pending and not _discovery_busy():
                self._open_finder(_medialink())
            self._move()
        except Exception as exc:  # noqa: BLE001 - one bad packet can't stop it
            print("applibs.app.linklisten: %s: %s" % (self.name, exc))

    def _move(self):
        self._heard()
        if self.intercom is not None:
            self.intercom.service()
        else:
            self.link.frames()

    def _heard(self):
        """What came on the link, before the sound moves."""

    def notice(self):
        """The status bar icon and text for recent activity, if any."""
        if self._alerted is not None and ticks_diff(ticks_ms(), self._alerted) < SHOW_MS:
            return self.icon, self.message
        return None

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
        if user == self.app_name and self.running:
            self._close()
            self.paused = "%s is open" % linkapps.title(self.app_name)
        return self

    def handoff(self, user):
        """Pause for the app, passing it the live link when there's an alert."""
        link = None
        if user == self.app_name and self.link is not None and self.notice() and self.link.alive:
            link, self.link = self.link, None
        try:
            self.use(user)
        except Exception:
            if link is not None:
                link.close()
            raise
        return link

    def release(self, user):
        """Its own app closing gives the port back: the service listens again."""
        services.Service.release(self, user)
        if user == self.app_name and self.running and self.link is None:
            try:
                self.restart()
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
        if self.running and self.app_name not in self.users:
            self._close()
            self.setup = linkapps.config(self.app_name)
            try:
                self._open()
            except Exception as exc:
                self._close()
                self.paused = str(exc)
                raise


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

    def _close(self):
        self._rang = None
        _Listener._close(self)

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


class _Searcher(_Listener):
    """Connect to a sender by address or by name."""

    def __init__(self, app, settings):
        _Listener.__init__(self, app, settings)
        self._looked = None
        self._searching = False

    def _open(self):
        self._looked = None
        _Listener._open(self)

    def _opened(self):
        self._looked = None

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
            self._connect([(self.setup[self.peer_key], address)])
        elif self.finder is not None and not self._searching:
            self._searching = True
            finder, name, link = self.finder, self.setup[self.peer_key], self.link

            def found(value, error):
                if self.link is link and self.finder is finder:
                    self._found(value, error)

            def released():
                _finder_searches.remove(finder)

            _finder_searches.append(finder)
            try:
                _worker().submit(lambda: finder.find(name, timeout=1), found,
                                 key=self.name + "-find", owner=self, release=released)
            except Exception:
                released()
                self._searching = False
                raise

    def _close_finder(self):
        if self._searching:
            _worker().cancel(self)
            self._searching = False
        _Listener._close_finder(self)

    def _found(self, value, error):
        self._searching = False
        if error is not None:
            print("applibs.app.linklisten: looking for %s: %s" % (self.title, error))
        elif self.link is not None:
            self._connect(value)

    def _connect(self, peers):
        medialink = _medialink()
        for _name, address in peers:
            try:
                self.link.connect(address)
                break
            except medialink.PeerUnreachable:
                pass

class BabyListener(_Searcher):
    """Baby monitor's listener side, as a service."""

    name = "babymonitor"
    title = "Baby monitor listener"
    app_name = "medialink_baby_monitor"
    about = "Play every sound the baby monitor hears, with any app open."
    peer_key = "name"

    def sound(self):
        """Whether the monitor's sound is playing now."""
        medialink = _medialink()
        return self.link is not None and self.link.floor == medialink.LISTENING

    def notice(self):
        """``(icon, text)`` for the bar while the room's sound plays, else None."""
        if not self.sound():
            return None
        return "child_care", "Sound"


class _AdvertisedListener(_Listener):
    """Let the other side find this listener on the local network."""

    name_key = "name"

    def __init__(self, app, settings):
        _Listener.__init__(self, app, settings)
        self._advertisement = None

    def _open(self):
        _Listener._open(self)
        if self._finder_pending:
            self._advertise(_medialink())

    def _advertise(self, medialink):
        if self._advertisement is not None:
            return True
        advertisement = None
        try:
            with getattr(multimer, "uninterrupted", multimer.hold)():
                advertisement = medialink.SSDP()
                advertisement.advertise(self.setup[self.name_key], self.setup["port"])
        except (AttributeError, ImportError, OSError):
            if advertisement is not None:
                advertisement.deinit()
            return False
        self._advertisement = advertisement
        self._finder_pending = False
        return True

    def _open_finder(self, medialink):
        # Network can advertise one name. SSDP keeps a separate entry per
        # listener, even while another Link mode advertises through Network.
        if not self._advertise(medialink):
            _Listener._open_finder(self, medialink)

    def _opened(self):
        self.finder.advertise(self.setup[self.name_key], self.setup["port"])

    def _close(self):
        if self._advertisement is not None:
            self._advertisement.deinit()
            self._advertisement = None
        _Listener._close(self)


class _TalkListener(_AdvertisedListener):
    """Play incoming speech and offer to open the two-way controls."""

    def _move(self):
        spurts = self.intercom.stats.get("spurts", 0)
        try:
            self.intercom.service()
        finally:
            if self.link.floor == _medialink().LISTENING or self.intercom.stats.get("spurts", 0) != spurts:
                self._alerted = ticks_ms()


class WalkieListener(_TalkListener):
    """Play incoming Walkie-talkie speech and show a Link alert."""

    name = "walkietalkie"
    app_name = "medialink_walkie_talkie"
    title = message = "Walkie-talkie"
    icon = "record_voice_over"
    about = "Play incoming speech over the local network, with any app open."


class HandsFreeListener(_TalkListener):
    """Play incoming Hands free speech and show a Link alert."""

    name = "handsfree"
    app_name = "medialink_hands_free"
    title = message = "Hands free"
    icon = "phone_in_talk"
    about = "Play incoming speech, with any app open."


class VideoDoorbellListener(_Searcher):
    """Offer to open Video doorbell when a picture arrives inside."""

    name = "videodoorbell"
    app_name = "medialink_video_doorbell"
    title = message = "Video doorbell"
    icon = "videocam"
    about = "Get an alert when the door camera sends a picture. Use on the Inside device."
    plays_audio = False
    side, side_label = "inside", "Inside"
    peer_key = "door"

    def _open(self):
        _Searcher._open(self)
        self._video = _medialink().Video(self.link)
        self._saw_picture = False

    def _close(self):
        self._video = None
        _Searcher._close(self)

    def _heard(self):
        _Searcher._heard(self)
        if not self.link.alive:
            self._saw_picture = False
        if self._video.receive() is not None and not self._saw_picture:
            self._saw_picture = True
            self._alerted = ticks_ms()


class _ConnectionListener(_AdvertisedListener):
    """Show an alert when a peer connects."""

    plays_audio = False

    def _open(self):
        _AdvertisedListener._open(self)
        self._connected = None

    def _heard(self):
        self.link.poll()
        connection = None
        if self.link.alive and self.link.peer_token is not None:
            connection = self.link.peer, self.link.peer_token
        if connection is not None and connection != self._connected:
            self._alerted = ticks_ms()
        self._connected = connection


class VideophoneListener(_ConnectionListener):
    """Offer to open Videophone when the other phone connects."""

    name = "videophone"
    app_name = "medialink_videophone"
    title = "Videophone"
    message = "Video call"
    icon = "video_call"
    about = "Get an alert when the other phone connects."


class SurveillanceListener(_ConnectionListener):
    """Offer to start the camera when a watcher connects."""

    name = "surveillance"
    app_name = "medialink_surveillance_camera"
    name_key = "camera"
    title = "Surveillance camera"
    message = "Watcher connected"
    icon = "camera_outdoor"
    about = "Get an alert when a watcher connects. Use on the Camera device."
    side, side_label = "camera", "The camera"
