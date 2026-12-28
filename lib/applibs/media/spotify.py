# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Spotify speaker: Spotify plays through the board, whatever app is open.

Turn it on in Settings, on the Sound page ("Spotify speaker"; it's off until
you do). Once Wi-Fi is up the board shows in Spotify's list of devices, on a
phone or a computer, and plays what you send it through Home, Clock and every
app in between. It keeps running across a restart: the setting is kept by
`applibs.app.services`.

The Spotify app is the speaker's screen and its remote: it shows the running
speaker and opens nothing of its own.

What it keeps, in the Spotify app's data folder (``/data/spotify`` on a board):

``earful.credentials``
    The speaker's pairing, written there after a phone or a computer first
    picks it. Until one has, Spotify won't start it from its Web API.
``config.json`` (optional)
    ``{"name": "Kitchen", "volume": 60}``: the speaker's name in Spotify's
    list, and its volume when it starts.

It needs a firmware with earful, the Spotify Connect module; without it the
service isn't offered. The audio output opens only when Spotify sends sound,
and closes after `IDLE_MS` with nothing playing, so a speaker nobody plays to
holds no audio buffers.
"""

import json
import sys

from multimer import ticks_diff, ticks_ms

from applibs.app import data as appdata
from applibs.app import clock as appclock
from applibs.app import net as appnet
from applibs.app import services
from applibs.app._board import _has_role

#: Spotify's data folder, under the data root: the Spotify app's own.
FOLDER = "spotify"
CRED_FILE = "earful.credentials"
CONFIG_FILE = "config.json"
#: A desktop's speaker has a name of its own, so it never takes a board's
#: place in Spotify's devices.
DEFAULT_NAME = "PyDevices desktop" if appdata.desktop() else "PyDevices"
DEFAULT_VOLUME = 70
RATE = 44100
#: How often the speaker moves sound to the output while it's open.
PUMP_MS = 10
#: How often it looks in while the output is closed: for Wi-Fi, a pairing to
#: keep, and sound starting (which opens the output on its own).
IDLE_TICK_MS = 250
#: The audio output closes after this long with nothing playing.
IDLE_MS = 30000
#: Seconds of sound the board's output holds: rides out a slow tick.
RING_SECONDS = 4
#: How often a new pairing is looked for and kept.
SAVE_MS = 1000
#: Seconds of sound a computer's output is kept ahead by, when it doesn't
#: say how much room it has: rides out an app opening, and a full queue
#: would make each write wait.
HOST_SECONDS = 2
#: What the speaker counts its own work as, with the worker.
USER = "spotify"
SILENCE = bytes(4 * RATE * PUMP_MS // 1000)  # 10 ms of 44.1 kHz stereo 16-bit


def _read(path, mode="rb"):
    try:
        with open(path, mode) as f:
            return f.read()
    except OSError:
        return None


def folder():
    """The Spotify app's data folder, where the speaker keeps its pairing."""
    return appdata.app_dir(FOLDER)


def config():
    """The speaker's name and starting volume: ``{"name", "volume"}``, from
    the folder's ``config.json`` over the defaults."""
    out = {"name": DEFAULT_NAME, "volume": DEFAULT_VOLUME}
    text = _read(appdata.join(folder(), CONFIG_FILE), "r")
    if text:
        try:
            kept = json.loads(text)
        except ValueError:
            print("spotify: %s isn't JSON; using the defaults" % CONFIG_FILE)
            kept = None
        if isinstance(kept, dict):
            out.update({k: kept[k] for k in ("name", "volume") if k in kept})
    return out


def _earful():
    """earful, or None where this firmware has none."""
    try:
        import earful
    except ImportError:
        return None
    return earful if earful.available() else None


def _online():
    """True once the board is on its network: always on a desktop."""
    if appdata.desktop():
        return True
    if not _has_role("wlan"):
        from applibs.app import wifi

        return wifi.ip() is not None
    try:
        import network
    except ImportError:
        return True
    try:
        return network.WLAN(network.STA_IF).isconnected()
    except Exception:  # noqa: BLE001 - a port with no station interface
        return False


def _clock_set():
    """True when the board's clock has been set: earful stamps what it tells
    Spotify with it, and a transfer starts at the wrong place without."""
    if not appclock.sets_clock():
        return True
    import time

    return time.localtime()[0] >= 2025


def _endpoints(kind):
    """endpointkit's registry and what's in use for *kind*, or (None, [])."""
    try:
        import endpointkit
    except ImportError:
        return None, []
    return endpointkit.registry, endpointkit.registry.selected(kind)


def _device(endpoints):
    """The sound device a computer opens for *endpoints*, or None."""
    for ep in endpoints:
        return ep.caps.get("device")
    return None


def _computer():
    return appdata.desktop()


def open_output(fmt, device=None):
    """Open a sound output for *fmt*: a computer's audio out on *device*, or
    a stream on a board's audio pump.

    Returns:
        tuple: ``(host, stream, transport)``. *host* is a computer's opened
        audio out, else None; *stream* is the pump stream and *transport*
        the board's audio out under it, else None.
    """
    from boarddev import pcm_out

    out = transport = pcm_out(fmt, **({} if device is None else {"device": device}))
    while transport is not None and getattr(transport, "wire", None) is None:
        transport = getattr(transport, "_inner", None)
    if transport is None:
        # No I2S wire to pump: a computer, whose own audio out takes the writes.
        out.open()
        return out, None, None
    from audiodev import pump

    driver = pump.BusioDriver(transport.wire, fmt, power=getattr(transport, "audio_power", None),
                              volume=transport.volume, transport=transport)
    frames = 256
    stream = pump.attach_stream(fmt, driver=driver, frames=frames, capacity=max(2, fmt.rate * RING_SECONDS // frames))
    return None, stream, transport


class Output:
    """The speaker's sound output, as earful writes to it: opened on the
    first write, closed by `close` and opened again by the next.

    On a board it's a stream on the audio pump, mixed with whatever else the
    board plays and following the output chosen in Connections; on a
    computer it's the sound device chosen there, opened at once and kept,
    since a computer's queued sink stalls until sound starts without a
    keepalive.

    Args:
        fmt: the ``AudioFormat`` earful plays: 44.1 kHz stereo 16-bit.
        device: a computer's sound device, or None for the default.
    """

    def __init__(self, fmt, device=None):
        self.fmt = fmt
        self.device = device
        self.volume = DEFAULT_VOLUME
        #: True on a computer, whose output earful writes to directly.
        self.host = _computer()
        #: How many times the output was opened.
        self.opened = 0
        self._stream = None
        self._transport = None
        self._host = None
        if self.host:
            self._open()

    @property
    def open(self):
        """True while the output holds sound buffers."""
        return self._stream is not None or self._host is not None

    def _open(self):
        self._host, self._stream, self._transport = open_output(self.fmt, self.device)
        self.host = self._host is not None
        self.opened += 1
        self.set_volume(self.volume)

    def close(self):
        """Give the output back: the pump stops when nothing else plays, and
        the codec powers down."""
        stream, self._stream = self._stream, None
        self._transport = None
        if stream is not None:
            stream.deinit()
        host, self._host = self._host, None
        if host is not None:
            host.close()

    def move(self, device):
        """A computer's speaker plays on *device* from here. Raises, keeping
        the output it has, when *device* can't be opened."""
        if not self.host or device == self.device:
            return
        old_host, old_device = self._host, self.device
        self.device = device
        self._host = None
        try:
            self._open()
        except Exception:
            self._host, self.device = old_host, old_device
            raise
        if old_host is not None:
            old_host.close()

    # -- what earful calls -------------------------------------------------------

    def write(self, buf):
        if not self.open:
            self._open()
        if self._host is not None:
            return self._host.write(buf)
        return self._stream.write(buf)

    def space(self):
        if self._host is not None:
            # A computer's output queues what it's given and says nothing
            # about room: keep it HOST_SECONDS ahead.
            space = getattr(self._host, "space", None)
            if space is not None:
                return space()
            return max(0, self.fmt.rate * 4 * HOST_SECONDS - self.queued_size())
        if self._stream is None:
            return self.fmt.rate * 4  # a second's room: the first write opens it
        return self._stream.space()

    def queued_size(self):
        if self._host is not None:
            queued_size = getattr(self._host, "queued_size", None)
            return 0 if queued_size is None else queued_size()
        if self._stream is None:
            return 0
        return self._stream.level()

    def service(self):
        if self._host is not None:
            service = getattr(self._host, "service", None)
            if service is not None:
                service()

    def clear(self):
        # earful calls this when it clears its own ring (pause, skip, seek):
        # without it the pump plays out what it holds, seconds of it.
        if self._host is not None:
            clear = getattr(self._host, "clear", None)
            if clear is not None:
                clear()
        elif self._stream is not None and self._stream.ring is not None:
            self._stream.ring.clear()

    def set_volume(self, volume):
        self.volume = volume
        if self._transport is not None:
            self._transport.set_volume(volume)
        elif self._host is not None:
            set_volume = getattr(self._host, "set_volume", None)
            if set_volume is not None:
                set_volume(volume)


class Speaker(services.Service):
    """The Spotify speaker service. `services` makes and starts it; a screen
    takes it with ``services.get("spotify")``.

    What a screen reads:

    - `dev`: earful's ``Device`` once it's up, else None;
    - `name_shown`: what Spotify calls it;
    - `out`: its `Output`, where `Output.host` says it plays on a computer;
    - `status`: what it's doing or why it isn't, or "".

    What it hears, through `listen`: ``("ready", dev)`` when the speaker comes
    up, ``("events", batch)`` with earful's state changes (``(kind, value)``
    pairs), ``("status", text)``, and ``("stopped", None)`` when it's turned
    off.

    Args:
        app: what its timers run on (``launcher.app``).
        settings (dict): ``on``.
    """

    name = "spotify"
    title = "Spotify speaker"
    page = "Sound"
    defaults = {"on": False}
    about = ("Be a Spotify speaker: the board shows in Spotify's devices on your phone or computer, "
             "and plays whatever app is open.")

    @classmethod
    def available(cls):
        return not appnet.BROWSER and _earful() is not None

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        conf = config()
        #: What Spotify calls it.
        self.name_shown = conf["name"]
        self.volume = conf["volume"]
        self.dev = None
        self.out = None
        self.status = ""
        #: Whether Spotify has this board as its active device, as earful last said.
        self.active = False
        self._saved = None
        self._saved_at = ticks_ms()
        self._idle = None
        self._tick_ms = 0
        self._ticker = None
        self._clock = "unset"
        self._follow = None

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        if _earful() is None:
            raise OSError("the Spotify speaker needs a firmware with earful")
        self._saved = _read(appdata.join(folder(), CRED_FILE))
        self.say("joining Wi-Fi...")
        self._pace(IDLE_TICK_MS)

    def stop(self):
        self.tell("stopped")
        dev, self.dev = self.dev, None
        if dev is not None:
            try:
                self._keep_pairing(dev)
            except Exception as e:  # noqa: BLE001 - it still stops
                print("spotify: pairing not saved:", e)
            dev.stop()  # its threads, the pairing server, mDNS
        out, self.out = self.out, None
        if out is not None:
            out.close()
        self._unfollow()
        try:
            from applibs.app.worker import shared

            shared().cancel(self)
        except ImportError:
            pass
        self._ticker = None
        services.Service.stop(self)
        print("spotify: speaker off")

    def shed(self):
        """Close the audio output while nothing plays."""
        out = self.out
        if out is None or out.host or not out.open or self._playing():
            return False
        out.close()
        self._idle = None
        self._pace(IDLE_TICK_MS)
        return True

    def say(self, text):
        """Set `status`, and tell the listeners."""
        self.status = text
        self.tell("status", text)

    # -- starting --------------------------------------------------------------

    def _pace(self, ms):
        if self._tick_ms == ms and self._ticker is not None:
            return
        if self._ticker is not None:
            self._ticker.deinit()
        self._tick_ms = ms
        self._ticker = self.every(ms, self._tick)

    def _bring_up(self):
        # Wi-Fi first, then the clock, then the speaker: one step per tick.
        if not _online():
            return
        if self._clock == "unset":
            if _clock_set():
                self._clock = "set"
            else:
                self._clock = "asking"
                self.say("setting the clock...")
                from applibs.app.worker import shared

                shared().submit(appclock.ntp, self._clock_done, key="spotify-ntp", owner=self)
        if self._clock == "asking":
            return
        self._start_speaker()

    def _clock_done(self, value, error):
        if error is not None:
            # It starts all the same: a transfer may begin at the wrong place.
            print("spotify: no clock from NTP: %s" % (error,))
        self._clock = "set"

    def _start_speaker(self):
        import earful
        from audiodev import AudioFormat

        try:
            reg, chosen = _endpoints("audio.out")
            self.out = Output(AudioFormat(RATE, 2, 16), _device(chosen) if appdata.desktop() else None)
            self.out.volume = self.volume
            if self._saved:
                earful.set_credentials(self._saved)
            dev = earful.Device(name=self.name_shown, bitrate=160)
            dev.volume = self.volume
            dev.start()
            dev.attach(self.out)
        except Exception as e:  # noqa: BLE001 - say why; Settings shows it
            self.say("speaker failed: %s" % (e,))
            sys.print_exception(e)
            out, self.out = self.out, None
            if out is not None:
                out.close()
            self._ticker.deinit()
            self._ticker = None
            return
        self.dev = dev
        if self.out.host:
            self._follow_output(reg)
            self._pace(PUMP_MS)
        self.say("")
        print("spotify: speaker %s up" % self.name_shown)
        self.tell("ready", dev)

    def _follow_output(self, reg):
        # A computer's speaker moves to the sound output chosen in Connections;
        # a board's pump follows that choice itself.
        if reg is None:
            return
        last = [_device(reg.selected("audio.out"))]

        def heard(event, kind):
            device = _device(reg.selected("audio.out"))
            if device == last[0] or self.out is None:
                return
            last[0] = device
            try:
                self.out.move(device)
            except Exception as e:  # noqa: BLE001 - it keeps playing where it was
                self.say("can't play on that output: %s" % (e,))

        self._follow = (reg, reg.subscribe("audio.out", heard))

    def _unfollow(self):
        follow, self._follow = self._follow, None
        if follow is not None:
            follow[0].unsubscribe(follow[1])

    # -- running ---------------------------------------------------------------

    def _playing(self):
        dev = self.dev
        return dev is not None and bool(dev.playing)

    def _tick(self, t=None):
        dev = self.dev
        if not self.running:
            return  # fired as it stopped: its timer had already gone off
        if dev is None:
            self._bring_up()
            return
        out = self.out
        dev.service()
        if out.host and not dev.playing and out.queued_size() < 4 * len(SILENCE):
            out.write(SILENCE)
            out.service()
        events = getattr(dev, "events", None)
        if events is not None:
            batch = events()  # an empty tuple, without allocating, when nothing changed
            if batch:
                for kind, value in batch:
                    if kind == "active":
                        self.active = bool(value)
                self.tell("events", batch)
        if out.open and self._tick_ms != PUMP_MS:
            self._pace(PUMP_MS)  # sound started: move it every PUMP_MS from here
        if ticks_diff(ticks_ms(), self._saved_at) >= SAVE_MS:
            self._saved_at = ticks_ms()
            self._keep_pairing(dev)
        self._idle_check()

    def _idle_check(self):
        out = self.out
        if out.host or not out.open or self._playing() or out.queued_size() > 0:
            self._idle = None
            return
        if self._idle is None:
            self._idle = ticks_ms()
        elif ticks_diff(ticks_ms(), self._idle) >= IDLE_MS:
            out.close()
            self._idle = None
            self._pace(IDLE_TICK_MS)

    def _keep_pairing(self, dev):
        # earful pairs in RAM; the speaker keeps it in the data folder,
        # rewritten only when it changed (a new pairing), so the flash sees
        # one write.
        import earful

        if not earful.has_credentials():
            return
        blob = earful.credentials()
        if blob and blob != self._saved:
            try:
                with open(appdata.join(folder(), CRED_FILE), "wb") as f:
                    f.write(blob)
                self._saved = blob
                print("spotify: pairing saved")
            except OSError as e:
                print("spotify: pairing not saved:", e)
