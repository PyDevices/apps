# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""``applibs.app.services`` and the Bluetooth speaker service, on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/btspeaker_contract.py
    python tests/appkit/btspeaker_contract.py --plant=own-sink   # must FAIL

A stand-in ``btclassic`` and stand-ins for audiodev's Bluetooth providers
play the board. It prints one PASS/FAIL line per check and exits non-zero on
any failure. ``--plant=NAME`` breaks the speaker in one known way first (see
``PLANTS``), and the check that guards against it must fail.

It needs a folder to write in, from ``APPKIT_TEST_DIR``.
"""

import sys

try:
    _here = __file__
except NameError:  # pragma: no cover
    _here = sys.argv[0]
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path.insert(0, _dir)
sys.path.insert(0, _dir + _sep + ".." + _sep + ".." + _sep + "lib")

import json
import os

# endpointkit is a package of omnipython's, beside the lib the harness names,
# and its source goes ahead of any copy frozen into the interpreter.
_omni_lib = os.getenv("OMNIPYTHON_LIB")
if _omni_lib:
    sys.path.insert(0, _omni_lib.rstrip("/\\").rsplit(_sep, 1)[0] + _sep + "packages" + _sep + "endpointkit")

import endpointkit
from applibs.app import data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/btspeaker-data"
CONNECTION, TRACK, PLAYING, STREAM, FORMAT, PEER, COVER, VOLUME = 1, 2, 4, 8, 16, 32, 64, 128
AUDIO, CALL, PHONE, NOTIFY = 256, 512, 1024, 2048


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class Radio:
    def __init__(self):
        self.on = False

    def active(self, on=None):
        if on is None:
            return self.on
        self.on = bool(on)
        return None

    def config(self, key):
        if key == "name":
            return "test-speaker"
        raise ValueError(key)


class Sink:
    def __init__(self):
        self.stopped = False
        self.connected = False
        self.peer = None
        self.streaming = False
        self.playing = False
        self.sample_rate = 0
        self.bits = 0

    def changes(self):
        bits, self.bits = self.bits, 0
        return bits

    def readinto(self, buf):
        return 0

    def deinit(self):
        self.stopped = True


class Hid:
    KEYBOARD = b"keyboard"

    def __init__(self, bt, descriptor):
        expect(bt.active())
        expect(descriptor == self.KEYBOARD)
        self.connected = False
        self.peer = None
        self.keys = []

    def connect(self, peer):
        self.peer = peer  # the remote completes the connection later

    def consumer(self, usage):
        if not self.connected:
            return False
        self.keys.append(usage)
        return True

    def deinit(self):
        self.connected = False


class Btclassic:
    """Stands in for ``btclassic``: counts the sinks made."""

    def __init__(self):
        self.radio = Radio()
        self.made = []
        for name, bit in (("CONNECTION", CONNECTION), ("TRACK", TRACK), ("PLAYING", PLAYING), ("STREAM", STREAM),
                          ("FORMAT", FORMAT), ("PEER", PEER), ("COVER", COVER), ("VOLUME", VOLUME),
                          ("AUDIO", AUDIO), ("CALL", CALL), ("PHONE", PHONE), ("NOTIFY", NOTIFY)):
            setattr(self, name, bit)

    HIDDevice = Hid

    def Bluetooth(self):
        return self.radio

    def AudioSink(self, bt, buffer_ms=0):
        sink = Sink()
        self.made.append(sink)
        bt.active(True)
        return sink


class Timer:
    def __init__(self, cb):
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    """What the speaker's timers run on."""

    def __init__(self):
        self.timers = []
        self.once = []

    def every(self, ms, cb):
        t = Timer(cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        t = Timer(cb)
        self.once.append(t)
        return t

    def fire(self):
        once, self.once = self.once, []
        for t in once:
            if t.running:
                t.running = False
                t.cb(t)


class BluetoothIn(endpointkit.Provider):
    """Shaped like audiodev's: one sink, counted users, the radio on when it starts."""

    resource_group = "bt-sink"

    def __init__(self, bc):
        endpointkit.Provider.__init__(self, "audio.in", "bt-in", ("bt.a2dp",))
        self.bc = bc
        self.sink = None
        self.users = []

    def scan(self):
        return [self.endpoint("sink", "Bluetooth", device="sink")]

    def start(self, user):
        if self.sink is None:
            self.sink = self.bc.AudioSink(self.bc.radio)
        if user not in self.users:
            self.users.append(user)
        return self.sink

    def release(self, user):
        self.users = [u for u in self.users if u != user]
        if not self.users:
            self.stop()

    def apply(self, endpoint, chosen):
        if chosen:
            self.start(self.kind)
        else:
            self.release(self.kind)

    def stop(self):
        self.users = []
        if self.sink is not None:
            self.sink.deinit()
            self.sink = None


class BluetoothRemote(endpointkit.Provider):
    transport = "bt"
    role = endpointkit.USE
    resource_group = "bt-sink"

    def __init__(self, sink):
        endpointkit.Provider.__init__(self, "media", "bt-remote", ("bt.a2dp",))
        self.sink = sink

    def scan(self):
        return [self.endpoint("sink", "Bluetooth", device=PHONE)]

    def apply(self, endpoint, chosen):
        if chosen:
            self.sink.start(self.kind)
        else:
            self.sink.release(self.kind)

    def stop(self):
        self.sink.release(self.kind)


class BluetoothOut(endpointkit.Provider):
    def __init__(self):
        endpointkit.Provider.__init__(self, "audio.out", "bt-out", ("bt.a2dp",))

    def scan(self):
        return [self.endpoint("spk", "A Bluetooth speaker")]

    def apply(self, endpoint, chosen):
        pass


class Transport:
    c_sink_ahead_ms = 10  # a USB speaker's


class Out:
    def __init__(self, rate):
        self.rate = rate
        self.closed = False
        self.transport = Transport()
        OUTS.append(self)

    def play(self, sample):
        self.sample = sample

    def stop(self):
        pass

    def close(self):
        self.closed = True


class UnpumpedOut(Out):
    """An output the audio pump doesn't pull, such as a rate-converting USB speaker."""

    pumped = False

    def __init__(self, rate):
        Out.__init__(self, rate)
        self.attached = 0
        self.detached = 0
        self.serviced = 0
        self._sub = None

    def attach(self, app):
        expect(self._sub is None, "output attached twice without detaching")
        self.attached += 1
        self._sub = app.every(40, lambda _t=None: self.service())
        return self

    def detach(self):
        self.detached += 1
        sub, self._sub = self._sub, None
        if sub is not None:
            sub.deinit()

    def service(self):
        self.serviced += 1


class PumpedOut(UnpumpedOut):
    """An output on the audio pump: must not be attached to the app tick."""

    pumped = True


OUTS = []
BOARD = {}
PHONE = "bt:" + b"phone!".hex()  # the device Now Playing's endpoint belongs to
_ORIG_SPEAKER = None


def board(registered=True):
    """A fresh pretend board: btclassic, the providers and the services' state."""
    global _ORIG_SPEAKER
    services._reset()
    mod = sys.modules.get("applibs.bt.btspeaker")
    if mod is not None and _ORIG_SPEAKER is not None:
        mod._speaker = _ORIG_SPEAKER
    for f in (services.FILE, "btreceiver/config.json"):
        try:
            os.remove(ROOT + "/" + f)
        except OSError:
            pass
    bc = Btclassic()
    sys.modules["btclassic"] = bc
    reg = endpointkit.Registry()
    endpointkit.registry = reg
    endpointkit.add_kind("media", endpointkit.ONE, "Now playing", "music_note")
    sink = BluetoothIn(bc)
    if registered:
        for p in (sink, BluetoothRemote(sink), BluetoothOut()):
            reg.register(p)
    app = App()
    services.boot(app)
    OUTS[:] = []
    BOARD.update(bc=bc, reg=reg, provider=sink, app=app)
    return bc, reg, sink, app


def saved():
    try:
        with open(ROOT + "/" + services.FILE) as f:
            return json.loads(f.read())
    except OSError:
        return {}


# -- the checks ------------------------------------------------------------------


@check
def boot_starts_nothing_and_imports_nothing():
    board()
    expect(services.get("btspeaker") is None, "a service started with nothing saved")
    expect("applibs.bt.btspeaker" not in sys.modules, "boot imported a service that's off")
    expect(saved() == {}, "boot wrote settings: %r" % saved())


@check
def on_starts_it_and_keeps_only_that():
    bc, reg, provider, app = board()
    svc = services.enable("btspeaker", True)
    expect(svc is not None and svc.running, "it isn't running")
    expect(services.get("btspeaker") is svc, "get() doesn't return it")
    expect(saved() == {"btspeaker": {"on": True}}, "saved %r" % saved())
    services.enable("btspeaker", False)
    expect(services.get("btspeaker") is None and not svc.running, "off didn't stop it")
    expect(saved() == {}, "off left %r" % saved())


@check
def contacts_and_calls_share_the_callers_book():
    class Book:
        connected = True
        truncated = False

        def pull(self, name, *, offset, count, timeout):
            return [(name, offset, count)]

    board()
    svc = services.enable("btspeaker", True)
    book = svc.st["book"] = Book()
    expect(svc.contacts(5, 3) == [("pb", 5, 3)])
    expect(svc.recents(10) == [("cch", 10, 2)])
    for book.connected, book.truncated in ((False, False), (True, True)):
        try:
            svc.contacts()
        except OSError:
            pass
        else:
            raise AssertionError("listed an unavailable or partial page")
    svc.st["book"] = None
    services.enable("btspeaker", False)


@check
def it_takes_the_sink_connections_runs():
    bc, reg, provider, app = board()
    reg.select("audio.in", "bt-in:sink")
    running = provider.sink
    svc = services.enable("btspeaker", True)
    expect(svc.sink is running, "the speaker made a sink of its own")
    expect(len(bc.made) == 1, "%d sinks made" % len(bc.made))
    services.enable("btspeaker", False)
    expect(not running.stopped, "turning the speaker off stopped the sink audio.in chose")
    expect(bc.radio.on, "the radio went off under audio.in's sink")
    expect(provider.users == ["audio.in"], "users left: %r" % provider.users)


@check
def alone_off_stops_the_sink_and_the_radio():
    bc, reg, provider, app = board()
    svc = services.enable("btspeaker", True)
    sink = svc.sink
    expect(bc.radio.on and not sink.stopped, "the sink isn't running")
    services.enable("btspeaker", False)
    expect(sink.stopped, "the sink still runs")
    expect(provider.sink is None and provider.users == [], "users left: %r" % provider.users)
    expect(not bc.radio.on, "the radio stayed on")


@check
def off_leaves_the_radio_to_another_service_on_it():
    bc, reg, provider, app = board(registered=False)
    svc = services.enable("btspeaker", True)
    sink = svc.sink
    # Receive files came on after the speaker had turned the radio on.
    services.take_radio("bluetooth", "btfiles", True)
    services.enable("btspeaker", False)
    expect(sink.stopped, "the sink still runs")
    expect(bc.radio.on, "the radio went off under Receive files")
    expect(services.give_radio("bluetooth", "btfiles"), "Receive files, last, wasn't told to turn it off")


@check
def a_tick_that_fires_as_it_stops_does_nothing():
    board()
    svc = services.enable("btspeaker", True)
    services.enable("btspeaker", False)
    svc._tick()  # a timer that had already gone off when it stopped


@check
def with_no_provider_it_opens_its_own_sink():
    bc, reg, provider, app = board(registered=False)
    svc = services.enable("btspeaker", True)
    expect(bc.made == [svc.sink], "sinks made: %r" % bc.made)
    sink = svc.sink
    services.enable("btspeaker", False)
    expect(sink.stopped and not bc.radio.on, "its own sink or the radio still runs")


@check
def it_holds_now_playing_without_saving_it():
    bc, reg, provider, app = board()
    services.enable("btspeaker", True)
    expect(reg.selection("media") == ["bt-remote:sink"], "selection %r" % reg.selection("media"))
    expect(reg.chosen("media") == [], "the hold was saved as a choice: %r" % reg.chosen("media"))
    services.enable("btspeaker", False)
    expect(reg.selection("media") == [], "the hold stayed: %r" % reg.selection("media"))


@check
def choosing_a_bluetooth_speaker_asks_then_turns_it_off():
    bc, reg, provider, app = board()
    svc = services.enable("btspeaker", True)
    sink = svc.sink
    try:
        reg.select("audio.out", "bt-out:spk")
    except endpointkit.Conflict:
        pass
    else:
        raise AssertionError("choosing a Bluetooth speaker didn't ask first")
    expect(services.get("btspeaker") is svc, "asking turned it off")
    reg.select("audio.out", "bt-out:spk", confirm=True)
    app.fire()
    expect(services.get("btspeaker") is None and not services.enabled("btspeaker"), "it's still on")
    expect(sink.stopped and not bc.radio.on, "the sink or the radio still runs")


@check
def a_bluetooth_speaker_chosen_keeps_it_off():
    bc, reg, provider, app = board()
    reg.select("audio.out", "bt-out:spk")
    try:
        services.enable("btspeaker", True)
    except OSError as e:
        expect("Bluetooth speaker" in str(e), "it says %r" % str(e))
    else:
        raise AssertionError("it turned on over a Bluetooth speaker")
    expect(services.get("btspeaker") is None and not services.enabled("btspeaker"), "it's on")
    expect(saved() == {}, "the failed start was saved: %r" % saved())
    expect(provider.sink is None, "the sink was left running")


@check
def a_restart_brings_it_back():
    bc, reg, provider, app = board()
    services.enable("btspeaker", True)
    # A new program: the same file, nothing running.
    svc = services.get("btspeaker")
    svc.stop()
    services._running.clear()
    services._settings = None
    provider.stop()
    started = services.boot(App())
    expect("btspeaker" in started, "boot didn't start it: %r" % (started,))
    expect(services.get("btspeaker").running, "it isn't running")


class HandsFree:
    def __init__(self, bt, buffer_ms=0, channels=1):
        self.channel_count = channels
        self.stopped = False

    def deinit(self):
        self.stopped = True


class CallRole:
    """Stands in for audiodev's shared hands-free unit."""

    def __init__(self):
        self.unit = None
        self.users = []

    def share(self, user, channels=2):
        if self.unit is None:
            self.unit = HandsFree(None, channels=channels)
        self.users.append(user)
        return self.unit

    def stop(self, kind, local_id=None):
        self.users = [u for u in self.users if u != kind]
        if not self.users and self.unit is not None:
            self.unit.deinit()
            self.unit = None


class CallIn(endpointkit.Provider):
    def __init__(self, role):
        endpointkit.Provider.__init__(self, "audio.in", "bt-call-in")
        self.role = role

    def scan(self):
        return [self.endpoint("phone", "Phone calls over Bluetooth")]

    def apply(self, endpoint, chosen):
        pass


@check
def it_shares_the_hands_free_unit_connections_runs():
    bc, reg, provider, app = board()
    role = CallRole()
    reg.register(CallIn(role))
    bc.HandsFree = HandsFree
    from applibs.bt import btspeaker as bs

    hf = bs._open_handsfree(bc.radio, None, bc)
    expect(hf is role.unit, "the speaker made a hands-free unit of its own")
    expect(hf.channel_count == 2, "a shared unit started with %d channels" % hf.channel_count)
    role.users.append("audio.in")  # Connections chose the phone too
    bs._close_handsfree(hf)
    expect(not hf.stopped, "closing the speaker's link stopped the unit audio.in chose")
    expect(role.users == ["audio.in"], "users left: %r" % role.users)


@check
def with_no_call_provider_it_makes_its_own_hands_free_unit():
    bc, reg, provider, app = board()
    bc.HandsFree = HandsFree
    from applibs.bt import btspeaker as bs

    hf = bs._open_handsfree(bc.radio, None, bc)
    expect(isinstance(hf, HandsFree) and hf.channel_count == 2, "no stereo unit of its own")
    bs._close_handsfree(hf)
    expect(hf.stopped, "closing its own unit didn't stop it")


@check
def calls_and_texts_move_from_the_old_app():
    bc, reg, provider, app = board()
    data.makedirs(ROOT + "/btreceiver")
    with open(ROOT + "/btreceiver/config.json", "w") as f:
        f.write(json.dumps({"calls": True, "texts": False, "other": 1}))
    svc = services.enable("btspeaker", True)
    expect(svc.settings["calls"] is True and svc.settings["texts"] is False, "settings %r" % svc.settings)
    expect(saved() == {"btspeaker": {"on": True, "calls": True, "texts": False}}, "saved %r" % saved())
    with open(ROOT + "/btreceiver/config.json") as f:
        left = json.loads(f.read())
    expect(left == {"other": 1}, "config.json kept %r" % left)


@check
def the_output_opens_for_a_stream_and_follows_its_rate():
    bc, reg, provider, app = board()
    svc = playing_speaker()
    sink = svc.sink
    expect(len(OUTS) == 1 and OUTS[0].rate == 44100, "start didn't reserve 44.1 kHz output: %r" % [o.rate for o in OUTS])
    expect(svc.st["out"] is None and not hasattr(OUTS[0], "sample"), "the reserved output started playing before any stream")
    sink.connected = sink.streaming = True
    sink.sample_rate = 44100
    sink.bits = CONNECTION | STREAM | FORMAT
    svc._tick()
    expect(len(OUTS) == 1 and svc.st["out"] is OUTS[0], "44.1 kHz stream didn't reuse reserved output: %r" % [o.rate for o in OUTS])
    ahead = OUTS[0].transport.c_sink_ahead_ms
    want = svc_module().AHEAD_MS
    expect(ahead == want, "the output keeps %d ms ahead, not %d" % (ahead, want))
    expect(Transport.c_sink_ahead_ms == 10, "every USB speaker now keeps %d ms ahead" % Transport.c_sink_ahead_ms)
    sink.sample_rate = 48000
    sink.bits = FORMAT
    svc._tick()
    expect(len(OUTS) == 2 and OUTS[0].closed and OUTS[1].rate == 48000, "outputs %r" % [o.rate for o in OUTS])


@check
def an_unpumped_output_is_attached_serviced_and_detached():
    bc, reg, provider, app = board()
    svc = playing_speaker(UnpumpedOut)
    sink = svc.sink
    expect(len(OUTS) == 1 and OUTS[0].attached == 0, "reserved output attached before playing: %d" % OUTS[0].attached)

    # First open reuses the reserved 44.1 kHz output and attaches it once.
    sink.connected = sink.streaming = True
    sink.sample_rate = 44100
    sink.bits = CONNECTION | STREAM | FORMAT
    svc._tick()
    kept = OUTS[0]
    expect(svc.st["out"] is kept and kept.attached == 1 and kept._sub is not None and kept._sub.running,
           "unpumped output wasn't attached: attached=%d sub=%r" % (kept.attached, kept._sub))
    kept._sub.cb(None)
    expect(kept.serviced == 1, "attached timer didn't service the output: %d" % kept.serviced)

    # A second open while still attached must not attach a second timer.
    expect(svc.open_out(44100), "re-opening an active output failed")
    expect(kept.attached == 1, "output attached twice: %d" % kept.attached)

    # Closing detaches the timer; reopening reuses the kept output and attaches again.
    sub = kept._sub
    svc.close_out()
    expect(kept.detached == 1 and kept._sub is None and not sub.running,
           "close_out didn't detach: detached=%d running=%r" % (kept.detached, sub.running))
    expect(svc.open_out(44100), "reopening kept output failed")
    expect(len(OUTS) == 1 and kept.attached == 2 and kept._sub is not None and kept._sub.running,
           "reopened kept output wasn't attached once: attached=%d" % kept.attached)
    kept._sub.cb(None)
    expect(kept.serviced == 2, "reattached timer didn't service the output: %d" % kept.serviced)

    # Switching rates detaches the kept output and attaches the new one.
    sink.sample_rate = 48000
    sink.bits = FORMAT
    svc._tick()
    expect(len(OUTS) == 2 and kept.detached == 2 and kept._sub is None,
           "rate switch didn't detach old output: detached=%d" % kept.detached)
    second = OUTS[1]
    expect(svc.st["out"] is second and second.attached == 1 and second._sub is not None,
           "new 48 kHz output wasn't attached: attached=%d" % second.attached)

    # Call audio on an unpumped output is attached and detached too.
    class CallHF:
        audio = True
        sample_rate = 16000

        def stats(self):
            return {"sent": 0}

        def uplink(self, mic):
            pass

    svc.st["hf"] = CallHF()
    real_mic = svc.parts._microphone
    svc.parts._microphone = lambda rate: None
    try:
        svc.route_call()
    finally:
        svc.parts._microphone = real_mic
    expect(second.detached == 1 and second._sub is None, "route_call didn't detach music output")
    call_out = svc.st["call_out"]
    expect(call_out is OUTS[2] and call_out.attached == 1 and call_out._sub is not None,
           "call output wasn't attached: attached=%d" % call_out.attached)
    svc.drop_call()
    expect(call_out.detached == 1 and call_out._sub is None, "drop_call didn't detach call output")
    svc.st["hf"] = None

    # Stopping detaches any live output and never double-detaches the kept one.
    svc.open_out(44100)
    expect(kept.attached == 3 and kept._sub is not None, "kept output didn't reattach before stop")
    services.enable("btspeaker", False)
    expect(kept.detached == 3 and kept._sub is None, "stop didn't detach kept output: detached=%d" % kept.detached)

    # A pumped output needs no app tick.
    board()
    svc = playing_speaker(PumpedOut)
    sink = svc.sink
    sink.connected = sink.streaming = True
    sink.sample_rate = 44100
    sink.bits = CONNECTION | STREAM | FORMAT
    svc._tick()
    expect(OUTS[0].attached == 0, "pumped output was attached: %d" % OUTS[0].attached)
    services.enable("btspeaker", False)
    expect(OUTS[0].detached == 0, "pumped output was detached: %d" % OUTS[0].detached)


@check
def only_a_pulled_output_gets_the_bigger_mixer():
    from applibs.bt import btspeaker

    for kind, want in ((PumpedOut, [None]), (UnpumpedOut, [None, btspeaker.PULLED_MIX_BYTES])):
        board()
        svc = playing_speaker(kind)
        sizes = []
        svc.st["chimes"].mix = lambda rate, music=None, buffer_size=None: (sizes.append(buffer_size), music)[1]
        sink = svc.sink
        sink.connected = sink.streaming = True
        sink.sample_rate = 44100
        sink.bits = CONNECTION | STREAM | FORMAT
        svc._tick()
        expect(sizes == want, "%s mixer buffer sizes %r, wanted %r" % (kind.__name__, sizes, want))
        services.enable("btspeaker", False)


@check
def speaker_asks_for_buffered_latency():
    board()
    from applibs.bt import btspeaker

    seen = []

    class FakeBP:
        def audio_out(self, fmt, **kwargs):
            seen.append((fmt.rate, fmt.channels, fmt.bits, kwargs))
            return "out"

    old = sys.modules.get("board_peripherals")
    sys.modules["board_peripherals"] = FakeBP()
    try:
        got = btspeaker._speaker(44100)
    finally:
        if old is None:
            sys.modules.pop("board_peripherals", None)
        else:
            sys.modules["board_peripherals"] = old
    expect(got == "out", "speaker returned %r" % (got,))
    expect(seen == [(44100, 2, 16, {"latency": "buffered"})], "audio_out got %r" % (seen,))


@check
def a_quiet_output_closes_and_opens_again():
    bc, reg, provider, app = board()
    svc = playing_speaker()
    sink = svc.sink
    sink.connected = sink.streaming = True
    sink.sample_rate = 44100
    sink.bits = STREAM | FORMAT
    svc._tick()
    expect(not services.shed(), "shed closed the output while it streams")
    sink.streaming = False
    sink.bits = STREAM
    svc._tick()
    svc._tick()
    import multimer

    svc.st["idle"] = multimer.ticks_add(multimer.ticks_ms(), -svc_module().IDLE_MS)
    svc._tick()
    expect(OUTS[0].closed and svc.st["out"] is None, "a quiet output stayed open")
    sink.streaming = True
    sink.bits = STREAM
    svc._tick()
    expect(len(OUTS) == 1 and svc.st["out"] is OUTS[0], "reopening 44.1 kHz didn't reuse the reserved output: %r" % OUTS)
    sink.streaming = False
    expect(services.shed() and OUTS[0].closed, "shed didn't close a quiet output")


@check
def idle_sink_change_does_not_open_an_output():
    bc, reg, provider, app = board()
    svc = playing_speaker()
    sink = svc.sink
    sink.connected = True
    sink.streaming = False
    sink.sample_rate = 44100
    sink.bits = CONNECTION | FORMAT
    svc._tick()
    expect(svc.st["out"] is None and len(OUTS) == 1, "route() opened an output while nothing streams: %r %r" % (svc.st["out"], OUTS))
    sink.bits = FORMAT
    svc._tick()
    expect(svc.st["out"] is None and len(OUTS) == 1, "sink change opened an output while nothing streams: %r %r" % (svc.st["out"], OUTS))


@check
def chime_opens_and_plays_without_a_stream():
    bc, reg, provider, app = board()
    svc = playing_speaker()
    seen = []
    svc.st["chimes"].mix = lambda rate, music=None, buffer_size=None: (seen.append((rate, music)), music)[1]
    svc.chime("text")
    expect(len(OUTS) == 1 and svc.st["out"] is OUTS[0], "chime didn't reuse the reserved output: %r" % OUTS)
    expect(svc.st["chimes"].played[-1:] == ["text"], "chime didn't play: %r" % (svc.st["chimes"].played,))
    seen.clear()
    svc.close_out()
    expect(svc.open_out(44100, music=False), "open_out(music=False) failed")
    expect(seen == [(44100, None)], "chimes-alone open_out passed music: %r" % (seen,))


@check
def a_refused_output_is_tried_again_while_the_phone_plays():
    bc, reg, provider, app = board()
    refusals = [OSError(16), OSError(16)]

    def speaker(rate):
        if refusals:
            raise refusals.pop()
        return Out(rate)

    svc = playing_speaker(speaker)
    sink = svc.sink
    sink.connected = sink.streaming = True
    sink.sample_rate = 44100
    sink.bits = CONNECTION | STREAM | FORMAT
    svc._tick()
    expect(OUTS == [] and svc.status == "no audio out", "outputs %r, status %r" % (OUTS, svc.status))
    svc._tick()
    expect(OUTS == [], "tried again at once")
    import multimer

    svc.st["out_tried"] = multimer.ticks_add(multimer.ticks_ms(), -svc_module().OUT_RETRY_MS)
    svc._tick()
    expect(len(OUTS) == 1 and OUTS[0].rate == 44100, "not tried again: outputs %r" % OUTS)
    expect(svc.status == "", "status still %r" % svc.status)


class Msgs:
    """Stands in for ``btclassic.Messages``: counts the asks."""

    connected = False

    def __init__(self):
        self.asked = 0

    def connect(self, timeout=0):
        self.asked += 1

    def deinit(self):
        pass


PHONE = b"\x5c\xcb\x99\x1a\x2e\x07"


def _asking(known):
    """A speaker on a phone's link, its texts stand-in ready to count asks."""
    import multimer

    board()
    svc = playing_speaker()
    B = svc_module()
    svc.st["msgs"] = Msgs()
    svc.sink.connected = True
    svc.sink.peer = PHONE
    svc.settings["allowed"] = ["5ccb991a2e07"] if known else []

    def waited(back=B.MAP_WAIT_MS + 1000):
        svc.st["map_asked"] = multimer.ticks_add(multimer.ticks_ms(), -back)

    return svc, svc.st["msgs"], waited


@check
def a_new_phone_is_not_asked_for_texts_while_it_plays():
    """The phone's first-time permission dialog halts the stream it's playing."""
    svc, msgs, waited = _asking(False)
    sink = svc.sink
    waited()
    svc.call_messages()
    expect(msgs.asked == 0, "asked before the music had played")
    for mode in ("streaming", "playing"):
        setattr(sink, mode, True)
        waited()
        svc.call_messages()
        setattr(sink, mode, False)
        waited(0)
        svc.call_messages()
        expect(msgs.asked == 0, "asked while it was %s" % mode)
    waited()
    svc.call_messages()
    expect(msgs.asked == 1, "not asked once the music stopped: %d" % msgs.asked)


@check
def a_phone_that_has_connected_texts_before_is_asked_while_it_plays():
    svc, msgs, waited = _asking(True)
    svc.sink.streaming = svc.sink.playing = True
    svc.call_messages()
    expect(msgs.asked == 0, "asked before the wait was over")
    waited()
    svc.call_messages()
    expect(msgs.asked == 1, "a known phone wasn't asked on schedule: %d" % msgs.asked)


@check
def a_phone_is_remembered_once_its_texts_connect():
    svc, msgs, waited = _asking(False)
    expect(not svc._phone_known(), "a new phone was known")
    msgs.connected = True
    svc.call_messages()
    expect(svc.settings["allowed"] == ["5ccb991a2e07"], "not kept: %r" % (svc.settings["allowed"],))
    # a restart builds the service from the kept settings
    again = svc_module().Speaker(svc.app, dict(svc.settings))
    again.sink = Sink()
    again.sink.peer = PHONE
    expect(again._phone_known(), "forgotten by a restart")
    svc.sink.peer = b"\x01\x02\x03\x04\x05\x06"
    expect(not svc._phone_known(), "another phone was known")


@check
def users_are_counted_and_take_their_listeners():
    bc, reg, provider, app = board()
    svc = services.enable("btspeaker", True)
    heard = []
    svc.use("nowplaying")
    svc.use("nowplaying")
    svc.listen("nowplaying", lambda event, value: heard.append(event))
    svc.tell("sink", 1)
    expect(svc.users == ["nowplaying"] and heard == ["sink"], "users %r heard %r" % (svc.users, heard))
    svc.release("nowplaying")
    svc.tell("sink", 1)
    expect(svc.users == [] and heard == ["sink"], "a released user still hears: %r" % heard)
    expect(svc.running, "the last user's release stopped it: it runs until it's turned off")


@check
def a_media_remote_keeps_the_link_silent_and_targets_the_same_peer():
    bc, reg, provider, app = board()
    from applibs.bt import btspeaker

    btspeaker._speaker = Out
    reg.select("media", "bt-remote:sink")
    remote = btspeaker.MediaRemote(app)
    svc = remote.speaker
    sink = svc.sink
    sink.connected = sink.streaming = True
    sink.peer = b"phone!"
    sink.sample_rate = 44100
    sink.bits = CONNECTION | STREAM | FORMAT
    svc._tick()
    svc._tick()
    expect(OUTS == [], "metadata mode opened the audio output")
    expect(not services.enabled("btspeaker"))
    remote.follow()
    hid = remote.hid
    expect(hid.peer == sink.peer and not remote.key("play"))
    hid.connected = True
    for action in ("play", "next", "previous", "louder", "quieter"):
        expect(remote.key(action))
    expect(hid.keys == [0xCD, 0xB5, 0xB6, 0xE9, 0xEA], str(hid.keys))
    hid.peer = b"others"
    expect(not remote.key("play"))
    remote.close()
    expect(not hid.connected and not svc.running and provider.users == ["media"], "the tick lost the sink")
    reg.select("media", None)
    expect(provider.sink is None, "unticking left the sink running")


@check
def now_playing_follows_the_tick_in_connections():
    from applibs.bt import btspeaker

    bc, reg, provider, app = board()
    btspeaker._speaker = Out
    expect(not btspeaker._following(), "an unticked Now Playing followed the phone")
    remote = btspeaker.MediaRemote(app)
    expect(reg.pinned("media") == ("nowplaying", ["bt-remote:sink"]), "the app's own link isn't open")
    sink = remote.speaker.sink
    sink.connected = True
    sink.peer = b"phone!"
    remote.follow()
    remote.hid.connected = True
    expect(not remote.key("play") and remote.hid.keys == [], "a media key went to a device that isn't ticked")
    reg.enable(PHONE, "Now Playing", endpointkit.USE)
    expect(btspeaker._following() and remote.key("play") and remote.hid.keys == [0xCD], "the tick didn't turn it on")
    reg.enable(PHONE, "Now Playing", endpointkit.USE, on=False)
    expect(not btspeaker._following() and not remote.key("next") and remote.hid.keys == [0xCD], "unticking left it on")
    remote.close()
    real = btspeaker._registry
    btspeaker._registry = lambda: None
    try:
        expect(btspeaker._following(), "without Connections it must always follow")
    finally:
        btspeaker._registry = real


@check
def a_media_remote_leaves_the_enabled_speaker_running():
    bc, reg, provider, app = board()
    svc = services.enable("btspeaker", True)
    remote = svc_module().MediaRemote(app)
    expect(remote.speaker is svc)
    remote.close()
    expect(svc.running and services.enabled("btspeaker"))


@check
def enabling_the_speaker_during_a_remote_keeps_it_playing():
    for registered in (True, False):
        bc, reg, provider, app = board(registered=registered)
        from applibs.bt import btspeaker

        btspeaker._speaker = Out
        remote = btspeaker.MediaRemote(app)
        sink = remote.speaker.sink
        svc = services.enable("btspeaker", True)
        expect(svc.sink is sink, "enabling the speaker replaced the active sink")
        app.fire()
        expect(remote.speaker.running, "the speaker pin stopped the remote")
        svc.st["chimes"].mix = lambda rate, music=None, buffer_size=None: music
        sink.connected = sink.streaming = True
        sink.sample_rate = 44100
        sink.bits = CONNECTION | STREAM | FORMAT
        svc._tick()
        out = svc.st["out"]
        expect(out is not None, "the enabled speaker didn't open audio")
        remote.close()
        expect(svc.running and services.enabled("btspeaker") and bc.radio.on, "speaker or its radio stopped")
        expect(not sink.stopped and svc.st["out"] is out, "closing the remote stopped playback")
        if registered:
            expect(provider.sink is sink and "btspeaker" in provider.users, "the provider lost the speaker")
            expect(reg.pinned("media") == ("btspeaker", ["bt-remote:sink"]), "the speaker lost its pin")
        services.enable("btspeaker", False)
        expect(sink.stopped and not bc.radio.on, "the last user didn't release the sink and radio")


def svc_module():
    return sys.modules["applibs.bt.btspeaker"]


def playing_speaker(speaker=Out):
    """The speaker on, its output a stand-in that keeps what it opened."""
    global _ORIG_SPEAKER
    import applibs.bt.btspeaker as mod

    if _ORIG_SPEAKER is None:
        _ORIG_SPEAKER = mod._speaker
    mod._speaker = speaker
    svc = services.enable("btspeaker", True)
    svc.st["chimes"].mix = lambda rate, music=None, buffer_size=None: music
    return svc


# -- planted faults: each must make its check fail ---------------------------------


def _plant_own_sink():
    B = svc_module()
    B._sink_provider = lambda: None


def _plant_no_pin():
    B = svc_module()
    B.Speaker._pin = lambda self: None


def _plant_radio_alone():
    # Off turns the radio off whenever it found it off, whoever else uses it.
    services.give_radio = lambda radio, user, was_on=True: not was_on


def _plant_no_retry():
    B = svc_module()
    B.Speaker._retry_out = lambda self: None


def _plant_asks_while_playing():
    B = svc_module()
    real = B.Speaker.call_messages

    def call_messages(self):
        sink = self.sink
        was = sink.streaming, sink.playing
        sink.streaming = sink.playing = False
        self.st["map_heard"] = True
        try:
            real(self)
        finally:
            sink.streaming, sink.playing = was

    B.Speaker.call_messages = call_messages


def _plant_forgets_phone():
    svc_module().Speaker._remember_phone = lambda self: None


def _plant_waits_for_all():
    svc_module().Speaker._phone_known = lambda self: False


def _plant_eager_boot():
    import applibs.bt.btspeaker  # noqa: F401


def _plant_always_follows():
    svc_module()._following = lambda: True


def _plant_remote_output():
    original = svc_module().Speaker.route

    def route(self):
        self.metadata_only = False
        original(self)

    svc_module().Speaker.route = route


def _plant_shared_remote_owner():
    module = svc_module()
    original = module.Speaker.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.user = module.USER

    module.Speaker.__init__ = init


def _plant_no_reserve():
    module = svc_module()
    original = module.Speaker.start

    def start(self):
        original(self)
        self._kept = None
        self._kept_rate = 0

    module.Speaker.start = start


def _plant_no_reuse():
    module = svc_module()
    original = module.Speaker._close_idle

    def _close_idle(self):
        original(self)
        self._kept = None
        self._kept_rate = 0

    module.Speaker._close_idle = _close_idle


def _plant_route_when_idle():
    module = svc_module()

    def route(self):
        st = self.st
        if self.metadata_only or st["talking"]:
            return
        rate = self.sink.sample_rate
        if not rate or rate == st["rate"]:
            return
        self.close_out()
        st["rate"] = rate
        self.open_out(rate)

    module.Speaker.route = route


def _plant_chime_drops_music_flag():
    module = svc_module()
    original = module.Speaker.open_out

    def open_out(self, rate, music=True):
        return original(self, rate, music=True)

    module.Speaker.open_out = open_out


def _plant_no_attach():
    svc_module().Speaker._attach_out = lambda self, out: None


def _plant_big_mix_everywhere():
    module = svc_module()

    def _play(self, out, rate, source):
        out.play(self.st["chimes"].mix(rate, source, buffer_size=module.PULLED_MIX_BYTES))
        self._attach_out(out)

    module.Speaker._play = _play


def _plant_no_detach():
    svc_module().Speaker._detach_out = lambda self, out: None


def _plant_no_buffered_latency():
    module = svc_module()

    def _speaker(rate):
        import board_peripherals as bp
        from audiodev import AudioFormat

        return bp.audio_out(AudioFormat(rate, 2, 16))

    module._speaker = _speaker


PLANTS = {
    "asks-while-playing": (_plant_asks_while_playing, "a_new_phone_is_not_asked_for_texts_while_it_plays"),
    "forgets-phone": (_plant_forgets_phone, "a_phone_is_remembered_once_its_texts_connect"),
    "waits-for-all": (_plant_waits_for_all, "a_phone_that_has_connected_texts_before_is_asked_while_it_plays"),
    "no-reserve": (_plant_no_reserve, "the_output_opens_for_a_stream_and_follows_its_rate"),
    "no-reuse": (_plant_no_reuse, "a_quiet_output_closes_and_opens_again"),
    "route-when-idle": (_plant_route_when_idle, "idle_sink_change_does_not_open_an_output"),
    "chime-drops-music-flag": (_plant_chime_drops_music_flag, "chime_opens_and_plays_without_a_stream"),
    "no-attach": (_plant_no_attach, "an_unpumped_output_is_attached_serviced_and_detached"),
    "no-detach": (_plant_no_detach, "an_unpumped_output_is_attached_serviced_and_detached"),
    "no-buffered-latency": (_plant_no_buffered_latency, "speaker_asks_for_buffered_latency"),
    "big-mix-everywhere": (_plant_big_mix_everywhere, "only_a_pulled_output_gets_the_bigger_mixer"),
    "always-follows": (_plant_always_follows, "now_playing_follows_the_tick_in_connections"),
    "shared-remote-owner": (_plant_shared_remote_owner, "enabling_the_speaker_during_a_remote_keeps_it_playing"),
    "remote-output": (_plant_remote_output, "a_media_remote_keeps_the_link_silent_and_targets_the_same_peer"),
    "own-sink": (_plant_own_sink, "it_takes_the_sink_connections_runs"),
    "no-pin": (_plant_no_pin, "choosing_a_bluetooth_speaker_asks_then_turns_it_off"),
    "eager-boot": (_plant_eager_boot, "boot_starts_nothing_and_imports_nothing"),
    "radio-alone": (_plant_radio_alone, "off_leaves_the_radio_to_another_service_on_it"),
    "no-retry": (_plant_no_retry, "a_refused_output_is_tried_again_while_the_phone_plays"),
}


def run(only=None):
    failed = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, "-", repr(exc))
        else:
            print("PASS", fn.__name__)
    total = len(only) if only else len(TESTS)
    print("{} checks, {} failed ({})".format(total, failed, sys.implementation.name))
    return failed


def main(argv):
    data.set_root(ROOT)
    data.makedirs(ROOT)
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            name = arg.split("=", 1)[1]
            plant, target = PLANTS[name]
            if name != "eager-boot":
                import applibs.bt.btspeaker  # noqa: F401
            plant()
            only.append(target)
            print("PLANTED", name, "->", target)
        else:
            only.append(arg)
    code = 1 if run(only) else 0
    services._reset()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
