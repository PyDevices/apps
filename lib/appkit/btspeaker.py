# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Bluetooth speaker: a phone plays through the board, whatever app is open.

Turn it on in Settings (it's off until you do). The board then shows up on a
phone as a speaker, and what the phone plays comes out of the board's
``audio_out``, through Home, Clock and every app in between. It keeps
running across a restart: the setting is kept by `appkit.services`.

Two settings go with it, both in Settings:

- ``calls`` (off until you turn it on): the board is the phone's hands-free
  unit, as a car kit is. A ringing call chimes, and an answered call can play
  through the board's speaker and take its microphones.
- ``texts`` (on): a new text on the phone chimes once, over the music. The
  phone asks its owner to allow this the first time.

Bluetooth Receiver is the speaker's screen: the cover, the track, the
buttons, and a call's card. It shows the running speaker and opens nothing of
its own.

The speaker opens the audio output only when a phone streams, plays the
music and the chimes through one mixer on the audio pump, opens it again
when the stream's rate changes, and closes it after `IDLE_MS` with nothing
playing. Where Connections lists the board's sink (audiodev's ``bt-in``),
the speaker uses that one, so the two never fight over it, and it holds the
Now playing choice while it runs, so choosing a Bluetooth speaker to play to
asks first, and turns this off.
"""

import json
import sys

from multimer import ticks_diff, ticks_ms

from . import data as appdata
from . import services
from .chimes import Chimes

UI_MS = 250  # how often the speaker reads the sink
# A phone starting a stream sends about twice as fast for a second or two:
# this rides that out. Half of it is the delay to the speaker.
BUFFER_MS = 1000
# Calling the phone's hands-free side when the calls setting is on: the
# first try waits this long after the unit starts, which a call made at once
# misses, and there are this many tries in all.
HF_RETRY_MS = 3000
HF_TRIES = 3
RING_MS = 4000  # how often a ringing call chimes
# The phone's message service, for the new-text chime: the first try waits
# this long after the music connects, which leaves the phone to set up its
# other links first. A try the phone hasn't answered in MAP_PENDING_MS is
# taken as failed.
MAP_WAIT_MS = 4000
MAP_TRIES = 3
MAP_PENDING_MS = 40000
MAP_BYTES = 4096  # the replies kept: only the phone's answer to notify()
#: The audio output closes after this long with nothing streaming, chiming
#: or on a call, and opens again when the phone plays.
IDLE_MS = 30000
#: Sound kept queued in an output that would keep less. The phone's music
#: isn't live, so a little more costs nothing, and while the chip decodes
#: Bluetooth audio a USB speaker kept 10 ms ahead ran dry once a second.
AHEAD_MS = 30
#: What the speaker counts as among the sink's users, and what its pin on
#: the Now playing choice is called.
USER = "btspeaker"
#: The Now playing kind and the sink's endpoint in it (audiodev's ``bt-remote``).
MEDIA = "media"
MEDIA_ID = "bt-remote:sink"
#: Where Bluetooth Receiver kept these settings before the speaker did.
OLD_CONFIG = ("btreceiver", "config.json")
#: The radio, as `services.take_radio` counts its users.
RADIO = "bluetooth"


def _streaming(sink):
    """Whether audio flows from the sender, whatever its player reports."""
    return sink.connected and bool(getattr(sink, "streaming", False))


# -- the board's parts ----------------------------------------------------------
# A Speaker reaches the radio, the sink and the speaker through these, by
# name, on the module it's given: Bluetooth Receiver gives its own on a
# computer, where they're its demo's.


def _registry():
    """endpointkit's registry, or None where there's no endpointkit."""
    try:
        import endpointkit
    except ImportError:
        return None
    return endpointkit.registry


def _provider(kind, name):
    reg = _registry()
    if reg is None:
        return None
    for provider in reg.providers(kind):
        if provider.name == name:
            return provider
    return None


def _sink_provider():
    """The Connections provider that runs the board's Bluetooth sink
    (``bt-in``, audiodev's ``BluetoothIn``), or None where none is
    registered. The board has one sink: a second ``AudioSink`` takes over the
    running one, and closing it stops the sink for everyone."""
    provider = _provider("audio.in", "bt-in")
    return provider if provider is not None and hasattr(provider, "start") else None


def _open_sink():
    """``(radio, sink, bits, radio_was_on)``, or None without btclassic.
    Where Connections runs the sink, the speaker uses that one, as one of
    its users."""
    try:
        import btclassic
    except ImportError:
        return None
    bt = btclassic.Bluetooth()
    was_on = bt.active()
    provider = _sink_provider()
    if provider is not None:
        return bt, provider.start(USER), btclassic, was_on
    return bt, btclassic.AudioSink(bt, buffer_ms=BUFFER_MS), btclassic, was_on


def _close_sink(sink):
    """Let *sink* go: give it back to Connections where it came from there,
    which stops it only when nothing else uses it; else stop it. Returns
    whether it stopped."""
    provider = _sink_provider()
    if provider is not None and provider.sink is sink:
        provider.release(USER)
        return provider.sink is None
    sink.deinit()
    return True


def _open_handsfree(bt, sink, bits):
    """The phone's hands-free link, for the calls setting: btclassic's
    ``HandsFree``. None on a firmware whose btclassic has no hands-free unit."""
    make = getattr(bits, "HandsFree", None)
    if make is None:
        print("btspeaker: this btclassic has no HandsFree: no battery, signal or calls")
        return None
    # Stereo frames, the shape the speaker plays. It follows the sink's phone.
    share = _call_share()
    if share is not None:
        return share(USER, channels=2)
    return make(bt, channels=2)


def _call_share():
    """Connections' share of the board's one hands-free unit (audiodev's
    phone-call providers), or None where none is registered. A second
    ``HandsFree`` takes over the running one, and closing either stops it
    for both, so the speaker uses that one as one of its users."""
    provider = _provider("audio.in", "bt-call-in")
    return getattr(getattr(provider, "role", None), "share", None)


def _close_handsfree(hf):
    """Let *hf* go: give it back to Connections where it came from there,
    which stops it only when nothing else uses it; else stop it."""
    provider = _provider("audio.in", "bt-call-in")
    role = getattr(provider, "role", None)
    if role is not None and getattr(role, "share", None) is not None and role.unit is hf:
        role.stop(USER)
        return
    hf.deinit()


def _open_messages(bt, sink, bits):
    """The phone's message service, for the new-text chime: btclassic's
    ``Messages``. None on a firmware whose btclassic has no message client."""
    make = getattr(bits, "Messages", None)
    if make is None:
        print("btspeaker: this btclassic has no Messages: no chime for texts")
        return None
    return make(bt, max_bytes=MAP_BYTES)


def _speaker(rate):
    """The board's ``audio_out`` at *rate*, routed by Connections, or None
    where there's none."""
    try:
        import board_peripherals as bp
        from audiodev import AudioFormat
    except ImportError:
        return None
    make = getattr(bp, "audio_out", None)
    if make is None:
        return None
    return make(AudioFormat(rate, 2, 16))


def _microphone(rate):
    """The board's microphones, open, as one 16-bit channel at *rate*, for
    a call. None on a board with no ``pcm_in``."""
    try:
        import board_peripherals as bp
        from audiodev import AudioFormat
    except ImportError:
        return None
    make = getattr(bp, "pcm_in", None)
    if make is None:
        return None
    mic = make(AudioFormat(rate, 1, 16))
    mic.open()
    return mic


class Speaker(services.Service):
    """The Bluetooth speaker service. `services` makes and starts it; a
    screen takes it with ``services.get("btspeaker")``.

    What a screen reads:

    - `sink`: the ``btclassic.AudioSink`` (track, cover, controls);
    - ``st["hf"]``: the phone's hands-free link while calls are on, else None;
    - ``st["out"]``: the audio output while it's open;
    - `status`: why there's no sound ("no audio out"), or "".

    What it hears, through `listen`: ``("sink", bits)`` with the sink's
    changes, ``("phone", bits)`` with the hands-free link's, ``("calls",
    on)`` when that link opens or closes, ``("out", out)`` when the output
    opens or closes, ``("status", text)``, and ``("stopped", None)`` when the
    speaker is turned off.

    Args:
        app: what its timers run on (``launcher.app``, or a screen's scope).
        settings (dict): ``on``, ``calls`` and ``texts``.
        parts: the module whose ``_open_sink``, ``_close_sink``,
            ``_open_handsfree``, ``_open_messages``, ``_speaker`` and
            ``_microphone`` it uses; this one when None.
    """

    name = "btspeaker"
    title = "Bluetooth speaker"
    page = "Bluetooth"
    defaults = {"on": False, "calls": False, "texts": True}
    about = "A phone plays through the board, whatever app is open. Pair it with the board's name."
    options = (("calls", "Phone calls: the board is the phone's hands-free unit, and a call rings here."),
               ("texts", "Texts: a new text on the phone chimes once."))

    @classmethod
    def available(cls):
        try:
            import btclassic
        except ImportError:
            return False
        return hasattr(btclassic, "AudioSink")

    def __init__(self, app, settings, parts=None):
        services.Service.__init__(self, app, settings)
        self.parts = parts if parts is not None else sys.modules[__name__]
        self.bt = None
        self.sink = None
        self.bits = None
        self.was_on = True
        #: True over a demo's pretend phone, which has no audio.
        self.demo = False
        #: Why there's no sound, or "".
        self.status = ""
        #: The speaker's state, by the names Bluetooth Receiver used.
        self.st = {"sink": None, "hf": None, "out": None, "rate": 0, "call_out": None, "mic": None,
                   "muted": False, "talking": False, "takes_audio": True, "chimes": Chimes(), "rang": None,
                   "msgs": None, "map_tries": 0, "map_asked": ticks_ms(), "map_pending": False, "hf_tries": 0,
                   "hf_asked": ticks_ms(), "idle": None}
        self._pinned = False
        self._watch = None

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        before = None
        if self.parts is sys.modules[__name__]:
            self._migrate()
            # Read before the hold on Now playing starts the sink, which
            # turns the radio on: off, the speaker turns it off again.
            try:
                import btclassic

                before = btclassic.Bluetooth().active()
            except ImportError:
                pass
        self._pin()
        opened = self.parts._open_sink()
        if opened is None:
            raise OSError("the Bluetooth speaker needs a firmware with btclassic")
        self.bt, self.sink, self.bits, was_on = opened
        self.was_on = was_on if before is None else before
        # Receive files may use the radio too: the last of them turns it off.
        services.take_radio(RADIO, self.name, self.was_on)
        self.st["sink"] = self.sink
        self.demo = not hasattr(self.sink, "readinto")
        self.route()
        if self.settings.get("calls"):
            self.open_phone()
        if self.settings.get("texts"):
            self.open_texts()
        self.every(UI_MS, self._tick)
        print("btspeaker: on, as %s" % self.bt.config("name"))

    def stop(self):
        self.tell("stopped")
        st = self.st
        if st["hf"] is not None:
            self.drop_call()
        self.close_out()
        msgs = st["msgs"]
        st["msgs"] = None
        if msgs is not None:
            msgs.deinit()
        hf = st["hf"]
        st["hf"] = None
        if hf is not None:
            _close_handsfree(hf)
        self._unpin()
        sink = self.sink
        self.sink = st["sink"] = None
        last = services.give_radio(RADIO, self.name, self.was_on)
        if sink is not None and self.parts._close_sink(sink) and last:
            self.bt.active(False)
        services.Service.stop(self)
        print("btspeaker: off")

    def changed(self, key, value):
        if key == "calls":
            if value:
                self.open_phone()
            else:
                self.close_phone()
            self.tell("calls", bool(value))
        elif key == "texts":
            if value:
                self.open_texts()
            else:
                self.close_texts()

    def shed(self):
        """Close the audio output and the chimes while nothing plays."""
        st = self.st
        if st["out"] is None or st["talking"] or (self.sink is not None and _streaming(self.sink)):
            return False
        self._close_idle()
        return True

    def _migrate(self):
        # Bluetooth Receiver kept calls and texts in its config.json: they're
        # the speaker's now, read once and taken out of that file.
        path = appdata.join(appdata.root(), *OLD_CONFIG)
        try:
            with open(path) as f:
                kept = json.loads(f.read())
        except (OSError, ValueError):
            return
        if not isinstance(kept, dict):
            return
        moved = [k for k in ("calls", "texts") if k in kept]
        if not moved:
            return
        for k in moved:
            value = bool(kept.pop(k))
            self.settings[k] = value
            services.set_setting(self.name, k, value)
        try:
            with open(path, "w") as f:
                f.write(json.dumps(kept))
        except OSError as e:
            print("btspeaker: couldn't rewrite %s: %s" % (path, e))
        print("btspeaker: took %s from Bluetooth Receiver's settings" % ", ".join(moved))

    def _pin(self):
        # Hold the Now playing choice while on: Connections then knows the
        # sink is in use, and choosing a Bluetooth speaker to play to asks
        # first. It isn't saved: the speaker's own setting brings it back.
        reg = _registry()
        if reg is None or _provider(MEDIA, "bt-remote") is None or self.parts is not sys.modules[__name__]:
            return
        import endpointkit

        try:
            reg.pin(MEDIA, MEDIA_ID, USER)
        except endpointkit.Conflict as e:
            raise OSError("the board plays to a Bluetooth speaker now; choose another output first (%s)" % e)
        self._pinned = True
        self._watch = reg.subscribe(MEDIA, self._media_changed)

    def _unpin(self):
        if not self._pinned:
            return
        self._pinned = False
        reg = _registry()
        reg.unsubscribe(self._watch)
        self._watch = None
        reg.unpin(USER, MEDIA)

    def _media_changed(self, event, kind):
        # Something in Connections took the sink's resource with our pin's
        # leave: the speaker turns off, as if switched off in Settings.
        if not self._pinned or not self.running:
            return
        pin = _registry().pinned(MEDIA)
        if pin is None or pin[0] != USER or MEDIA_ID not in pin[1]:
            print("btspeaker: Connections took the Bluetooth sink; turning off")
            self.after(1, lambda t: services.enable(self.name, False))

    # -- the reader ------------------------------------------------------------

    def _tick(self, t=None):
        if self.sink is None:
            return  # fired as it stopped: its timer had already gone off
        st = self.st
        bits = self.bits
        if st["hf"] is not None:
            self.call_phone()
            changed = st["hf"].changes()
            if changed & (bits.CONNECTION | bits.AUDIO | bits.CALL):
                self.route_call()
            if changed:
                self.tell("phone", changed)
            self.ring()
        if st["msgs"] is not None:
            self.follow_texts()
        changed = self.sink.changes()
        if changed:
            self.route()
            self.tell("sink", changed)
        self._idle()

    def _idle(self):
        st = self.st
        if st["out"] is None or st["talking"] or _streaming(self.sink) or st["chimes"].sounding:
            st["idle"] = None
            return
        if st["idle"] is None:
            st["idle"] = ticks_ms()
        elif ticks_diff(ticks_ms(), st["idle"]) >= IDLE_MS:
            self._close_idle()

    def _close_idle(self):
        self.close_out()
        self.st["rate"] = 0
        self.st["idle"] = None

    def say(self, text):
        """Set `status`, and tell the listeners."""
        self.status = text
        self.tell("status", text)

    # -- the music ---------------------------------------------------------------

    def route(self):
        """Open the output at the stream's rate, and again if it changes. A
        call's audio has the output until it ends."""
        st = self.st
        if st["talking"]:
            return
        rate = self.sink.sample_rate
        if not rate or rate == st["rate"]:
            return
        if self.demo:  # the pretend phone has no audio: a chime's output stays
            st["rate"] = rate
            self.tell("out", st["out"])
            return
        self.close_out()
        st["rate"] = rate
        self.open_out(rate)

    def open_out(self, rate, music=True):
        """Open the output at *rate*, playing the music and the chimes through
        one mixer, or the chimes alone. The demo's pretend phone has no audio:
        there it plays the chimes alone."""
        st = self.st
        try:
            out = self.parts._speaker(rate)
            if out is None:
                if not self.demo:
                    self.say("no audio out")
                return False
            transport = getattr(out, "transport", None)
            if getattr(transport, "c_sink_ahead_ms", AHEAD_MS) < AHEAD_MS:
                transport.c_sink_ahead_ms = AHEAD_MS  # this output's own; the class keeps its own
            out.play(st["chimes"].mix(rate, self.sink if music else None))
            st["out"] = out
        except Exception as e:  # noqa: BLE001 - the screen still follows the sender
            print("btspeaker: no audio out:", e)
            if not self.demo:
                self.say("no audio out")
            return False
        if self.status:
            self.say("")
        self.tell("out", out)
        return True

    def chime(self, kind):
        """Chime for a "call" or a "text". On a call with its audio on the
        board, only the call's own chime goes over it while it rings. With no
        music yet, the output opens for the chime at the phone's usual rate,
        and stays open for the music to come."""
        st = self.st
        if st["talking"]:
            if kind == "call" and st["call_out"] is not None:
                print("btspeaker: chime for a call")
                st["chimes"].play(kind)
            return
        if st["out"] is None:
            rate = self.sink.sample_rate or 44100
            if not self.demo:
                st["rate"] = rate
            self.open_out(rate, music=not self.demo)
        print("btspeaker: chime for a %s" % kind)
        st["chimes"].play(kind)

    def close_out(self):
        """Close the output and the chimes' mixer."""
        st = self.st
        out = st["out"]
        st["out"] = None
        if out is not None:
            out.stop()
            out.close()
            self.tell("out", None)
        st["chimes"].close()

    # -- calls -------------------------------------------------------------------

    def open_phone(self):
        """The calls setting on: the phone's hands-free link, which brings its
        battery, its signal and its calls."""
        st = self.st
        if st["hf"] is not None:
            return
        hf = self.parts._open_handsfree(self.bt, self.sink, self.bits)
        if hf is None:
            return
        st["hf"] = hf
        # A firmware older than HandsFree.call_audio always takes the call's audio.
        st["takes_audio"] = getattr(hf, "call_audio", True)
        st["hf_tries"] = 0
        st["hf_asked"] = ticks_ms()
        self.call_phone()
        changed = hf.changes()
        if changed & (self.bits.CONNECTION | self.bits.AUDIO | self.bits.CALL):
            self.route_call()
        self.ring()

    def close_phone(self):
        """The calls setting off: the link goes, and with it a call's audio."""
        st = self.st
        hf = st["hf"]
        if hf is None:
            return
        self.drop_call()
        st["hf"] = None
        _close_handsfree(hf)
        st["muted"] = False
        st["rang"] = None
        self.route()

    def call_phone(self):
        """The link follows the sink when the sink connects, but not to a
        phone that was connected before the unit started: call that one a
        few times, a while apart. A computer never answers."""
        st = self.st
        hf = st["hf"]
        if hf.connected or not self.sink.connected or not hasattr(hf, "connect"):
            st["hf_tries"] = 0
            st["hf_asked"] = ticks_ms()
            return
        if st["hf_tries"] >= HF_TRIES or ticks_diff(ticks_ms(), st["hf_asked"]) < HF_RETRY_MS:
            return
        st["hf_tries"] += 1
        st["hf_asked"] = ticks_ms()
        try:
            hf.connect()
        except OSError as e:
            print("btspeaker: the phone's hands-free link:", e)

    def route_call(self):
        """The phone moves a call's audio to the board and back; the output
        follows it, and the microphones go with it. The music's output is
        closed first: it plays one stream at one rate."""
        st = self.st
        here = st["hf"].audio
        if here and not st["talking"]:
            self.close_out()
            st["rate"] = 0
            st["talking"] = True
            if self.demo:
                return
            rate = st["hf"].sample_rate
            try:
                out = self.parts._speaker(rate)
                if out is None:
                    self.say("no audio out")
                    return
                # A phone may bring the call's audio up while it still rings,
                # and send nothing until it's answered: the chime goes over it.
                out.play(st["chimes"].mix(rate, st["hf"]))
                st["call_out"] = out
            except Exception as e:  # noqa: BLE001
                print("btspeaker: no call audio out:", e)
                self.say("no audio out")
                return
            try:
                mic = self.parts._microphone(rate)
            except Exception as e:  # noqa: BLE001 - the caller still plays; they can't hear us
                print("btspeaker: no microphone for the call:", e)
                mic = None
            st["mic"] = mic
            if mic is not None and not st["muted"]:
                st["hf"].uplink(mic)
            print("btspeaker: call audio on the board at %d Hz, microphone %s" % (rate, "on" if mic else "none"))
        elif not here and st["talking"]:
            self.drop_call()
            self.route()

    def drop_call(self):
        """The call's audio leaves the board: its output and microphones close."""
        st = self.st
        st["talking"] = False
        if self.demo:
            return
        mic = st["mic"]
        st["mic"] = None
        if mic is not None:
            st["hf"].uplink(None)
            mic.close()
        out = st["call_out"]
        st["call_out"] = None
        if out is not None:
            out.stop()
            out.close()
            st["chimes"].close()
            print("btspeaker: call audio off the board; sent", st["hf"].stats().get("sent"), "frames")

    def mute(self):
        """Turn the call's microphones off, or on again."""
        st = self.st
        st["muted"] = not st["muted"]
        if st["mic"] is not None:
            st["hf"].uplink(None if st["muted"] else st["mic"])

    def ringing(self):
        """Who's calling while a call rings here: the caller as the phone
        gives it, "" when it gives none, and None when nothing rings."""
        hf = self.st["hf"]
        if hf is None or hf.call != "incoming":
            return None
        return hf.caller or ""

    def ring(self):
        """A ringing call chimes now and every RING_MS until it's answered or
        gone, over the phone's own ringtone if it sends one: a phone that
        rings in band can still send silence."""
        st = self.st
        if st["hf"].call != "incoming":
            st["rang"] = None
            return
        if st["rang"] is None or ticks_diff(ticks_ms(), st["rang"]) >= RING_MS:
            st["rang"] = ticks_ms()
            self.chime("call")

    # -- texts -------------------------------------------------------------------

    def open_texts(self):
        """The texts setting on: the phone's message service."""
        st = self.st
        if st["msgs"] is not None:
            return
        try:
            st["msgs"] = self.parts._open_messages(self.bt, self.sink, self.bits)
        except OSError as e:  # the music and calls go on without it
            print("btspeaker: no chime for texts:", e)
        st["map_tries"] = 0
        st["map_asked"] = ticks_ms()
        st["map_pending"] = False

    def close_texts(self):
        """The texts setting off: the message service goes."""
        msgs = self.st["msgs"]
        self.st["msgs"] = None
        if msgs is not None:
            msgs.deinit()

    def call_messages(self):
        """The message service follows the music's phone: asked for a few
        seconds after it connects, and again, a few times, if that fails. A
        computer has none, and is let be after MAP_TRIES."""
        st = self.st
        msgs = st["msgs"]
        now = ticks_ms()
        if msgs.connected or not self.sink.connected:
            st["map_tries"] = 0
            st["map_asked"] = now
            st["map_pending"] = False
            return
        if st["map_pending"] and ticks_diff(now, st["map_asked"]) < MAP_PENDING_MS:
            return
        if st["map_tries"] >= MAP_TRIES or ticks_diff(now, st["map_asked"]) < MAP_WAIT_MS:
            return
        st["map_tries"] += 1
        st["map_asked"] = now
        st["map_pending"] = True
        try:
            msgs.connect(timeout=0)
        except OSError as e:
            st["map_pending"] = False
            print("btspeaker: the phone's messages:", e)

    def follow_texts(self):
        """Chime once for any new texts the phone reported."""
        st = self.st
        msgs = st["msgs"]
        bits = self.bits
        self.call_messages()
        changed = msgs.changes()
        if changed & bits.CONNECTION:
            st["map_pending"] = False
            if msgs.connected:
                try:
                    msgs.notify()
                    print("btspeaker: the phone reports new texts")
                except OSError as e:
                    print("btspeaker: the phone won't report new texts:", e)
        if not (changed & bits.NOTIFY or msgs.events):
            return
        new = False
        while True:
            ev = msgs.event()
            if ev is None:
                break
            # A text the phone sent shows up too, in "sent" or "outbox".
            if ev.get("type") == "NewMessage" and ev.get("folder", "inbox").endswith("inbox"):
                new = True
        if new:
            self.chime("text")
