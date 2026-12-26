# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Bluetooth speaker: a phone plays through the board, whatever app is open.

Turn it on in Settings (it's off until you do). The board then shows up on a
phone as a speaker, and what the phone plays comes out of the board's
``audio_out``, through Home, Clock and every app in between. It keeps
running across a restart: the setting is kept by `applibs.app.services`.

Two settings go with it, both in Settings:

- ``calls`` (off until you turn it on): the board is the phone's hands-free
  unit, as a car kit is. A ringing call chimes and shows the caller's name
  from the phone's contacts, an answered call can play through the board's
  speaker and take its microphones, and `dial` has the phone call a number.
- ``texts`` (on): a new text on the phone chimes once, over the music, and
  is kept in `texts` to show and answer (`read_text`, `reply`). The phone
  asks its owner to allow this the first time.

Now Playing shows track details and sends media keys. Its metadata connection
can run with the speaker setting off.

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

from applibs.app import data as appdata
from applibs.app import services
from applibs.time.chimes import Chimes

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
_KNOWN_PHONES = 8  # how many phones whose messages connected it keeps
#: The replies kept: the phone's answer to notify(), a short listing of the
#: inbox, and one text. They're in PSRAM where the board has it.
MAP_BYTES = 16384
#: The texts kept to show, newest first.
TEXTS_KEPT = 5
#: How much of a text's start the phone sends with the listing, in
#: characters: what the bar and the card show before it's opened.
TEXT_START = 160
#: Room for a page of contacts or recent calls without their photos.
BOOK_BYTES = 4096
#: Records requested per page, to leave room for larger cards.
BOOK_PAGE = 2
#: The longest a caller's name is waited for, in milliseconds, and how long
#: the phone has to open its phone book: it asks its owner the first time.
BOOK_MS = 3000
BOOK_WAIT_MS = 30000
#: How many times the phone book is asked for on one hands-free link.
BOOK_TRIES = 2
#: The audio output closes after this long with nothing streaming, chiming
#: or on a call, and opens again when the phone plays.
IDLE_MS = 30000
#: An output that wouldn't open, as a USB speaker can't while the chip's DMA
#: memory is short, is tried again this often while the phone plays.
OUT_RETRY_MS = 2000
#: Sound kept queued in an output that would keep less. The phone's music
#: isn't live, so a little more costs nothing, and while the chip decodes
#: Bluetooth audio a USB speaker kept 10 ms ahead ran dry once a second.
AHEAD_MS = 30
#: The mixer's piece size for an output the interpreter pulls itself (a USB
#: speaker converting the rate): with the 1 KB default each pull cost more
#: than the audio it made. About 46 ms at 44.1 kHz.
PULLED_MIX_BYTES = 8192
#: What the speaker counts as among the sink's users, and what its pin on
#: the Now playing choice is called.
USER = "btspeaker"
_REMOTE_USER = "nowplaying"
#: The Now playing kind and the sink's endpoint in it (audiodev's ``bt-remote``).
MEDIA = "media"
MEDIA_ID = "bt-remote:sink"
#: Where Bluetooth Receiver kept these settings before the speaker did.
OLD_CONFIG = ("btreceiver", "config.json")
#: The radio, as `services.take_radio` counts its users.
RADIO = "bluetooth"


def _following():
    """Whether Now Playing is ticked in Connections, so the app follows the
    device playing to the board. Where there's no Connections it always does."""
    reg = _registry()
    if reg is None or _provider(MEDIA, "bt-remote") is None:
        return True
    return MEDIA_ID in reg.chosen(MEDIA)


def _streaming(sink):
    """Whether audio flows from the sender, whatever its player reports."""
    return sink.connected and bool(getattr(sink, "streaming", False))


# -- the board's parts ----------------------------------------------------------
# A Speaker reaches the radio, the sink and the speaker through these, by
# name, on the module it's given: Now Playing gives its own on a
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


_direct_sink = None
_direct_users = set()


def _open_sink(user):
    """``(radio, sink, bits, radio_was_on)``, or None without btclassic.
    Where Connections runs the sink, the speaker uses that one, as one of
    its users."""
    global _direct_sink
    try:
        import btclassic
    except ImportError:
        return None
    bt = btclassic.Bluetooth()
    was_on = bt.active()
    provider = _sink_provider()
    if provider is not None and _direct_sink is None:
        return bt, provider.start(user), btclassic, was_on
    if _direct_sink is None:
        _direct_sink = btclassic.AudioSink(bt, buffer_ms=BUFFER_MS)
    _direct_users.add(user)
    return bt, _direct_sink, btclassic, was_on


def _close_sink(sink, user):
    """Let *sink* go: give it back to Connections where it came from there,
    which stops it only when nothing else uses it; else stop it. Returns
    whether it stopped."""
    global _direct_sink
    provider = _sink_provider()
    if provider is not None and provider.sink is sink:
        provider.release(user)
        return provider.sink is None
    if sink is _direct_sink:
        _direct_users.discard(user)
        if _direct_users:
            return False
        _direct_sink = None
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


def _open_book(bt, bits):
    """The phone's contacts, for a caller's name: btclassic's ``PhoneBook``.
    None on a firmware whose btclassic has none."""
    make = getattr(bits, "PhoneBook", None)
    if make is None:
        return None
    return make(bt, max_bytes=BOOK_BYTES)


def _text(item):
    """A text as the speaker keeps it, from a listing's entry (or a report
    with the sender's name and the text's start in it)."""
    return {"handle": item.get("handle", ""), "sender": item.get("sender_name") or "",
            "number": item.get("sender_addressing") or "", "text": item.get("subject") or "",
            "time": item.get("datetime") or "", "whole": False}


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
    # "buffered" keeps 300 ms queued when an output pulls on the interpreter
    # thread (a USB speaker converting the rate), so a collection doesn't
    # run it dry.
    return make(AudioFormat(rate, 2, 16), latency="buffered")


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
    - `status`: why there's no sound ("no audio out"), or "";
    - `texts`: the texts that came while it ran, newest first, each a dict
      with ``handle``, ``sender`` (the phone's name for them, or ""),
      ``number``, ``text`` (its start, until `read_text` gets it all),
      ``time`` and ``whole``.

    What it hears, through `listen`: ``("sink", bits)`` with the sink's
    changes, ``("phone", bits)`` with the hands-free link's, ``("calls",
    on)`` when that link opens or closes, ``("out", out)`` when the output
    opens or closes, ``("status", text)``, ``("caller", name)`` when a
    ringing caller's name is found, ``("text", text)`` when a text comes,
    and ``("stopped", None)`` when the speaker is turned off.

    Args:
        app: what its timers run on (``launcher.app``, or a screen's scope).
        settings (dict): ``on``, ``calls`` and ``texts``.
        parts: the module whose ``_open_sink``, ``_close_sink``,
            ``_open_handsfree``, ``_open_messages``, ``_open_book``,
            ``_speaker`` and ``_microphone`` it uses; this one when None.
        metadata_only (bool): Keep the media link open without playing audio.
    """

    name = "btspeaker"
    title = "Bluetooth speaker"
    page = "Bluetooth"
    defaults = {"on": False, "calls": False, "texts": True}
    about = "A phone plays through the board, whatever app is open. Pair it with the board's name."
    options = (("calls", "Phone calls: the board is the phone's hands-free unit: a call rings here with the "
                         "caller's name, and Now Playing dials."),
               ("texts", "Texts: a new text on the phone chimes and shows, and you can answer it."))

    @classmethod
    def available(cls):
        try:
            import btclassic
        except ImportError:
            return False
        return hasattr(btclassic, "AudioSink")

    def __init__(self, app, settings, parts=None, *, metadata_only=False):
        services.Service.__init__(self, app, settings)
        self.parts = parts if parts is not None else sys.modules[__name__]
        self.metadata_only = metadata_only
        self.user = _REMOTE_USER if metadata_only else USER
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
                   "msgs": None, "map_tries": 0, "map_asked": ticks_ms(), "map_pending": False, "map_heard": False, "hf_tries": 0,
                   "hf_asked": ticks_ms(), "idle": None, "out_tried": None, "book": None, "book_asked": None, "book_tries": 0, "names": {}}
        #: The texts that came while it ran, newest first: see the class.
        self.texts = []
        self._pinned = False
        self._watch = None
        self._kept = None
        self._kept_rate = 0
        self._attached = []

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        before = None
        if self.parts is sys.modules[__name__]:
            if not self.metadata_only:
                self._migrate()
            # Read before the hold on Now playing starts the sink, which
            # turns the radio on: off, the speaker turns it off again.
            try:
                import btclassic

                before = btclassic.Bluetooth().active()
            except ImportError:
                pass
        self._pin()
        opened = (_open_sink(self.user) if self.parts is sys.modules[__name__]
                  else self.parts._open_sink())
        if opened is None:
            raise OSError("the Bluetooth speaker needs a firmware with btclassic")
        self.bt, self.sink, self.bits, was_on = opened
        self.was_on = was_on if before is None else before
        # Receive files may use the radio too: the last of them turns it off.
        services.take_radio(RADIO, self.user, self.was_on)
        self.st["sink"] = self.sink
        self.demo = not hasattr(self.sink, "readinto")
        if not self.metadata_only and not self.demo:
            try:
                out = self.parts._speaker(44100)
                if out is not None:
                    self._kept = out
                    self._kept_rate = 44100
            except Exception as e:  # noqa: BLE001
                print("btspeaker: couldn't reserve audio out:", e)
        self.route()
        if not self.metadata_only:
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
        kept = self._kept
        self._kept = None
        self._kept_rate = 0
        if kept is not None:
            self._detach_out(kept)
        msgs = st["msgs"]
        st["msgs"] = None
        if msgs is not None:
            msgs.deinit()
        self._close_book()
        hf = st["hf"]
        st["hf"] = None
        if hf is not None:
            _close_handsfree(hf)
        self._unpin()
        sink = self.sink
        self.sink = st["sink"] = None
        last = services.give_radio(RADIO, self.user, self.was_on)
        if sink is not None:
            stopped = (_close_sink(sink, self.user) if self.parts is sys.modules[__name__]
                       else self.parts._close_sink(sink))
            if stopped and last:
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
            reg.pin(MEDIA, MEDIA_ID, self.user)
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
        reg.unpin(self.user, MEDIA)

    def _media_changed(self, event, kind):
        # Something in Connections took the sink's resource with our pin's
        # leave: the speaker turns off, as if switched off in Settings.
        if not self._pinned or not self.running:
            return
        pin = _registry().pinned(MEDIA)
        # Either owner can have the newest pin while both use the same sink.
        if pin is None or MEDIA_ID not in pin[1]:
            print("btspeaker: Connections took the Bluetooth sink; turning off")
            if self.metadata_only:
                self.after(1, lambda t: self.stop())
            else:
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
            self.follow_book()
        if st["msgs"] is not None:
            self.follow_texts()
        changed = self.sink.changes()
        if changed:
            self.route()
            self.tell("sink", changed)
        else:
            if not self.metadata_only:
                self._retry_out()
        self._idle()

    def _retry_out(self):
        """Open the output again while the phone plays into none, a while
        after the last try failed."""
        st = self.st
        if st["out"] is not None or st["rate"] or not _streaming(self.sink):
            return
        tried = st["out_tried"]
        if tried is None or ticks_diff(ticks_ms(), tried) >= OUT_RETRY_MS:
            self.route()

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
        if self.metadata_only or st["talking"]:
            return
        rate = self.sink.sample_rate
        if not rate or rate == st["rate"]:
            return
        if self.demo:  # the pretend phone has no audio: a chime's output stays
            st["rate"] = rate
            self.tell("out", st["out"])
            return
        if st["out"] is None and not _streaming(self.sink):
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
            if self._kept is not None and self._kept_rate == rate:
                out = self._kept
            else:
                out = self.parts._speaker(rate)
            if out is None:
                if not self.demo:
                    self.say("no audio out")
                return self._out_failed()
            transport = getattr(out, "transport", None)
            if getattr(transport, "c_sink_ahead_ms", AHEAD_MS) < AHEAD_MS:
                transport.c_sink_ahead_ms = AHEAD_MS  # this output's own; the class keeps its own
            self._play(out, rate, self.sink if music else None)
            st["out"] = out
        except Exception as e:  # noqa: BLE001 - the screen still follows the sender
            print("btspeaker: no audio out:", e)
            if not self.demo:
                self.say("no audio out")
            return self._out_failed()
        if self.status:
            self.say("")
        self.tell("out", out)
        return True

    def _out_failed(self):
        # No rate: the tick tries again, where a rate kept would wait for the
        # stream's to change.
        self.st["rate"] = 0
        self.st["out_tried"] = ticks_ms()
        return False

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

    def _play(self, out, rate, source):
        """Play *source* with the chimes on *out*. An output the pump can't
        take is played again from a mixer with bigger pieces, and attached
        to the app tick."""
        chimes = self.st["chimes"]
        out.play(chimes.mix(rate, source))
        if not getattr(out, "pumped", True):
            out.play(chimes.mix(rate, source, buffer_size=PULLED_MIX_BYTES))
        self._attach_out(out)

    def _attach_out(self, out):
        """Service an output that isn't on the audio pump from the app tick."""
        if getattr(out, "pumped", True):
            self._detach_out(out)
            return
        if hasattr(out, "attach") and out not in self._attached:
            out.attach(self.app)
            self._attached.append(out)

    def _detach_out(self, out):
        """Stop servicing *out* if this speaker attached it."""
        if out in self._attached:
            self._attached.remove(out)
            detach = getattr(out, "detach", None)
            if detach is not None:
                detach()

    def close_out(self):
        """Close the output and the chimes' mixer."""
        st = self.st
        out = st["out"]
        st["out"] = None
        if out is not None:
            self._detach_out(out)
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
        self._close_book()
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
                self._play(out, rate, st["hf"])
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
            self._detach_out(out)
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
        """Who's calling while a call rings here: the caller's name from the
        phone's contacts once it's found, else the number as the phone gives
        it, "" when it gives none, and None when nothing rings."""
        hf = self.st["hf"]
        if hf is None or hf.call != "incoming":
            return None
        return self.name_of(hf.caller)

    def name_of(self, number):
        """The contact's name for *number* where the phone's contacts gave
        one while a call rang, else *number*."""
        return self.st["names"].get(number) or number or ""

    def dial(self, number=None):
        """Have the phone call *number*, or call the last number again with
        None. The call then shows as any other. A phone that won't make
        the call, with no last number say, refuses without a word: no call
        shows.

        Raises:
            OSError: there's no hands-free link to the phone (the calls
                setting is off, or the phone isn't connected).
        """
        hf = self.st["hf"]
        if hf is None or not hf.connected:
            raise OSError("no phone to dial with: turn on Phone calls, and connect the phone")
        number = "".join(c for c in (number or "") if c in "0123456789*#+")
        hf.dial(number or None)

    def follow_book(self):
        """The phone book opens once the hands-free link is up, ahead of any
        call, so a ringing call only asks it for a name. The phone asks its
        owner the first time; one that doesn't open in `BOOK_WAIT_MS` is
        asked again, up to `BOOK_TRIES` times on one link."""
        st = self.st
        hf = st["hf"]
        book = st["book"]
        if not hf.connected:
            st["book_tries"] = 0
            if book is not None:
                self._close_book()
            return
        if book is None:
            if st["book_tries"] >= BOOK_TRIES or hf.call not in (None, "idle"):
                return  # never on a call's path
            if st["book_asked"] is not None and ticks_diff(ticks_ms(), st["book_asked"]) < BOOK_WAIT_MS:
                return
            st["book_tries"] += 1
            st["book_asked"] = ticks_ms()
            try:
                book = st["book"] = self.parts._open_book(self.bt, self.bits)
                if book is None:
                    st["book_tries"] = BOOK_TRIES  # this firmware has none
                    return
                book.connect(timeout=0)
            except OSError as e:
                print("btspeaker: no contacts for callers' names:", e)
                self._close_book()
            return
        book.changes()
        if not book.connected and ticks_diff(ticks_ms(), st["book_asked"]) >= BOOK_WAIT_MS:
            print("btspeaker: the phone didn't open its contacts; allow access on the phone")
            self._close_book()

    def contacts(self, offset=0, count=BOOK_PAGE):
        """Read a page of contacts from the linked phone as PhoneBook records."""
        return self._page("pb", offset, count)

    def recents(self, offset=0, count=BOOK_PAGE):
        """Read a page of received, dialed and missed calls, newest first."""
        return self._page("cch", offset, count)

    def _page(self, name, offset, count):
        book = self.st["book"]
        if book is None or not book.connected:
            raise OSError("Turn on phone calls and allow contacts on the phone.")
        if count < 1 or offset < 0:
            raise ValueError("Choose a positive count and a nonnegative offset")
        records = book.pull(name, offset=offset, count=count, timeout=BOOK_MS)
        if book.truncated:
            raise OSError("The phone sent too much data for one page.")
        return records

    def _look_up(self):
        """The ringing caller's name from the phone's contacts, once per
        number, on a tick after the ring has shown. It needs the phone book
        `follow_book` opened; a lookup holds the screen for up to `BOOK_MS`."""
        st = self.st
        number = st["hf"].caller
        book = st["book"]
        if not number or number in st["names"] or book is None or not book.connected:
            return
        try:
            name = book.lookup(number, timeout=BOOK_MS)
        except OSError as e:
            print("btspeaker: no name for the caller:", e)
            name = None
        st["names"][number] = name or ""
        if name:
            self.tell("caller", name)

    def _close_book(self):
        book = self.st["book"]
        self.st["book"] = None
        if book is not None:
            book.deinit()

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
            return  # the chime starts first; the name comes on a later tick
        self._look_up()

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
        seconds after it connects. A phone this speaker has never connected
        it to is asked only after its music first stops, never while it plays,
        since the first-time permission dialog halts a stream; one that has
        connected it before won't see the dialog, and is asked at once. Asked
        again, a few times, if that fails. A computer has none, and is let be
        after MAP_TRIES."""
        st = self.st
        msgs = st["msgs"]
        now = ticks_ms()
        if msgs.connected or not self.sink.connected:
            if msgs.connected:
                self._remember_phone()
            st["map_tries"] = 0
            st["map_asked"] = now
            st["map_pending"] = False
            st["map_heard"] = False
            return
        if st["map_pending"] and ticks_diff(now, st["map_asked"]) < MAP_PENDING_MS:
            return
        if not self._phone_known():
            if _streaming(self.sink) or self.sink.playing:
                st["map_heard"] = True
                st["map_asked"] = now  # the wait starts over once the music stops
                return
            if not st["map_heard"]:
                return  # the phone's permission dialog stops music that has yet to start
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

    def _phone_key(self):
        """The music's phone as text, or None."""
        peer = getattr(self.sink, "peer", None)
        return None if peer is None else "".join("%02x" % b for b in peer)

    def _phone_known(self):
        """Whether this phone has connected the message service before. The
        demo's pretend phone has."""
        return self.demo or self._phone_key() in (self.settings.get("allowed") or ())

    def _remember_phone(self):
        """Keep the phone's address once its message service has connected,
        among the last _KNOWN_PHONES, in the service's saved settings."""
        key = self._phone_key()
        known = list(self.settings.get("allowed") or ())
        if key is None or key in known:
            return
        known = ([key] + known)[:_KNOWN_PHONES]
        self.settings["allowed"] = known
        if self.parts is sys.modules[__name__]:
            try:
                services.set_setting(self.name, "allowed", known)
            except OSError as e:
                print("btspeaker: couldn't keep the phone's address:", e)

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
        new = []
        while True:
            ev = msgs.event()
            if ev is None:
                break
            # A text the phone sent shows up too, in "sent" or "outbox".
            if ev.get("type") == "NewMessage" and ev.get("folder", "inbox").endswith("inbox"):
                new.append(ev)
        if new:
            self.chime("text")
            self._keep(new)

    def _keep(self, events):
        """Add the texts the phone reported to `texts`: who sent each and its
        start, from a short listing of the inbox, which leaves them unread
        on the phone. A phone that won't list gives what its reports say."""
        listed = {}
        try:
            for item in self.st["msgs"].list("inbox", count=TEXTS_KEPT, subject_length=TEXT_START):
                listed[item.get("handle")] = item
        except OSError as e:
            print("btspeaker: couldn't list the texts:", e)
        for ev in events:
            handle = ev.get("handle", "")
            text = _text(listed.get(handle) or ev)
            self.texts = [t for t in self.texts if t["handle"] != handle]
            self.texts.insert(0, text)
            del self.texts[TEXTS_KEPT:]
            print("btspeaker: a text from %s" % (text["sender"] or text["number"] or "someone"))
            self.tell("text", text)

    def read_text(self, text):
        """All of *text* (one of `texts`), from the phone: the phone marks
        it read. Returns it, with ``whole`` True once it's all there.

        Raises:
            OSError: the phone's message service isn't open, or the phone
                refused.
        """
        msgs = self._messages()
        got = msgs.get(text["handle"])
        text["text"] = got.get("text") or text["text"]
        sender = got.get("sender") or {}
        if not text["sender"]:
            text["sender"] = sender.get("name") or ""
        if not text["number"]:
            numbers = sender.get("numbers") or ()
            text["number"] = numbers[0][0] if numbers else ""
        text["whole"] = True
        return text

    def reply(self, text, words, folder="outbox"):
        """Answer *text* (one of `texts`) with *words*: the phone sends them
        to its sender as a text of its own. With *folder* ``"draft"`` the
        phone keeps it unsent, in its drafts. Returns the phone's handle for
        it.

        Raises:
            OSError: the phone's message service isn't open, there's no
                number to answer, or the phone refused.
        """
        msgs = self._messages()
        if not text.get("number"):
            raise OSError("no number to answer")
        return msgs.send(text["number"], words, folder=folder)

    def _messages(self):
        msgs = self.st["msgs"]
        if msgs is None or not msgs.connected:
            raise OSError("the phone's texts aren't open: turn on Texts, and allow access on the phone")
        return msgs


_MEDIA_KEYS = {"play": 0xCD, "next": 0xB5, "previous": 0xB6, "louder": 0xE9, "quieter": 0xEA}


class MediaRemote:
    """Follow an A2DP peer's track metadata and send it HID media keys, while
    Now Playing is ticked for it in Connections.

    A speaker already turned on in Settings keeps its own audio output.
    Otherwise the link is used only for metadata and closes with the remote.
    """

    def __init__(self, app):
        self.speaker = services.get("btspeaker")
        self.hid = None
        self._owned = self.speaker is None
        self._asked = None
        if self._owned:
            self.speaker = Speaker(app, {}, metadata_only=True)
        try:
            if self._owned:
                self.speaker.start()
            bits = self.speaker.bits
            if not hasattr(bits, "HIDDevice"):
                raise OSError("Media buttons need Bluetooth Classic HID support.")
            self.hid = bits.HIDDevice(self.speaker.bt, bits.HIDDevice.KEYBOARD)
        except BaseException:
            self.close()
            raise

    def follow(self):
        """Reconnect HID to the same peer that supplies track information."""
        sink = self.speaker.sink
        peer = sink.peer if sink is not None else None
        hid = self.hid
        if peer is None or hid.connected:
            self._asked = None
            return
        now = ticks_ms()
        if self._asked is not None and ticks_diff(now, self._asked) < 4000:
            return
        self._asked = now
        try:
            hid.connect(peer)
        except OSError:
            # The peer can also open HID itself, for example during pairing.
            pass

    def key(self, action):
        """Send a named media key. Return False if the player cannot receive it."""
        code = _MEDIA_KEYS[action]
        sink = self.speaker.sink
        hid = self.hid
        return bool(_following() and sink is not None and sink.connected and hid is not None
                    and hid.connected and hid.peer == sink.peer and hid.consumer(code))

    def close(self):
        """Give back HID and any speaker link opened for this remote."""
        hid = self.hid
        self.hid = None
        try:
            if hid is not None:
                hid.deinit()
        finally:
            if self._owned:
                self._owned = False
                if self.speaker.running:
                    self.speaker.stop()
