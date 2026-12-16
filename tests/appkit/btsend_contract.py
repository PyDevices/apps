# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send over Bluetooth (``applibs.bt.btsend``), on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/btsend_contract.py
    python tests/appkit/btsend_contract.py --plant=radio-off   # must FAIL

A stand-in ``btclassic`` with an ``ObjectPush`` plays the board's radio and
the phone at the other end. It prints one PASS/FAIL line per check and exits
non-zero on any failure. ``--plant=NAME`` breaks sending in one known way
first (see ``PLANTS``), and the check that guards against it must fail.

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

import errno
import os

from multimer import ticks_add, ticks_ms

from applibs.bt import btfiles, btsend
from applibs.app import data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/btsend-data"
PHONE = b"\x9c\x5f\xb0\x56\x67\x1b"
PC = b"\x10\x20\x30\x40\x50\x60"
WAIT_MS = btsend.WAIT_MS  # before a plant changes it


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
        self.pairs = [PHONE, PC]

    def active(self, on=None):
        if on is None:
            return self.on
        self.on = bool(on)
        return None

    def paired(self):
        return list(self.pairs)

    def config(self, key):
        if key == "name":
            return "test-board"
        raise ValueError(key)


class Push:
    """Shaped like btclassic's ObjectPush: one send at a time, which runs on
    after ``send(timeout=0)`` raises ETIMEDOUT, and the phone at the far end."""

    def __init__(self, bt, max_bytes=65536):
        bt.active(True)
        self.max_bytes = max_bytes
        self.listening = False
        self.stopped = False
        self.busy = False
        self.sent = 0
        self.got = []  # (name, data, addr, type) as the far end took it
        self.answer = "accept"  # or "refuse", or "silent"
        self.ticks = 0
        self._going = None

    def listen(self, on=True):
        self.listening = bool(on)

    # What Receive files looks at, sharing it: nothing comes in here.
    receiving = False
    truncated = False

    def received(self):
        return None

    def changes(self):
        return 0

    def send(self, name, data, addr=None, type=None, timeout=60000):
        if self.busy:
            raise OSError(16, "busy")
        if addr not in (PHONE, PC):
            raise OSError(5, "btclassic: the device couldn't be reached")
        self.busy = True
        self.sent = 0
        self._going = (name, bytes(data), addr, type)
        if timeout == 0:
            raise OSError(errno.ETIMEDOUT, "ETIMEDOUT")  # it goes on
        self.step(99)

    def pull(self, *, addr, timeout):
        if addr != PHONE:
            raise OSError("no card")
        if self.truncated:
            self.truncated = False
            return b"BEGIN:VCARD"
        return b"BEGIN:VCARD\r\nEND:VCARD\r\n"

    def step(self, n=1):
        """The far end's answer, after *n* of the radio's moments."""
        for _ in range(n):
            if not self.busy or self.answer == "silent":
                return
            self.busy = False
            if self.answer == "accept":
                self.sent = len(self._going[1])
                self.got.append(self._going)

    def deinit(self):
        self.listening = False
        self.busy = False
        self.stopped = True


class Btclassic:
    def __init__(self):
        self.radio = Radio()
        self.pushes = []

    def Bluetooth(self):
        return self.radio

    def ObjectPush(self, bt, max_bytes=65536):
        push = Push(bt, max_bytes)
        self.pushes.append(push)
        return push


class Timer:
    def __init__(self, cb):
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    def __init__(self):
        self.timers = []

    def every(self, ms, cb):
        t = Timer(cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        return self.every(ms, cb)

    def tick(self, n=1):
        for _ in range(n):
            for t in list(self.timers):
                if t.running:
                    t.cb(t)

    def running(self):
        return [t for t in self.timers if t.running]


def board():
    """A fresh pretend board: btclassic, the services' state, a file to send."""
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)
    except OSError:
        pass
    bc = Btclassic()
    sys.modules["btclassic"] = bc
    btsend._bits = bc
    app = App()
    services.boot(app)
    return bc, app


def make(name, body):
    path = ROOT + "/" + name
    with open(path, "wb") as f:
        f.write(body)
    return path


def sending(app, path, addr=PHONE):
    """Start a send; ``(send, outcomes)``, *outcomes* filling as it ends."""
    outcomes = []
    send = btsend.Send(path, addr, outcomes.append, app)
    send.start()
    return send, outcomes


# -- the checks ------------------------------------------------------------------


@check
def a_file_reaches_the_phone_byte_for_byte():
    bc, app = board()
    body = bytes(range(256)) * 40
    path = make("photo.jpg", body)
    send, outcomes = sending(app, path)
    push = bc.pushes[-1]
    expect(push.busy and outcomes == [], "it finished before the phone answered: %r" % (outcomes,))
    expect(app.running(), "nothing follows the send")
    push.step()
    app.tick()
    expect(outcomes == [None], "it says %r" % (outcomes,))
    expect(push.got == [("photo.jpg", body, PHONE, "image/jpeg")], "the phone got %r" % ([g[0] for g in push.got],))
    expect(not app.running(), "its timer runs on after the send")


@check
def a_refusal_says_so():
    bc, app = board()
    path = make("notes.txt", b"hello")
    send, outcomes = sending(app, path)
    push = bc.pushes[-1]
    push.answer = "refuse"
    push.step()
    app.tick()
    expect(len(outcomes) == 1 and outcomes[0] is not None and "turned it down" in outcomes[0],
           "it says %r" % (outcomes,))


@check
def a_phone_that_never_answers_is_let_go():
    bc, app = board()
    path = make("notes.txt", b"hello")
    send, outcomes = sending(app, path)
    push = bc.pushes[-1]
    push.answer = "silent"
    app.tick(3)
    expect(outcomes == [], "it gave up at once: %r" % (outcomes,))
    send.began = ticks_add(ticks_ms(), -WAIT_MS - 1)
    app.tick()
    expect(outcomes == ["no answer from the device"], "it says %r" % (outcomes,))
    expect(push.stopped and not bc.radio.on, "the send and the radio were left running")


@check
def a_device_out_of_reach_fails_at_once():
    bc, app = board()
    path = make("notes.txt", b"hello")
    send, outcomes = sending(app, path, b"\x00" * 6)
    expect(len(outcomes) == 1 and outcomes[0], "it says %r" % (outcomes,))
    expect(not app.running(), "a timer follows a send that never began")
    expect(not bc.radio.on, "the radio was off before; it stayed on")


@check
def the_radio_goes_back_as_it_was_found():
    bc, app = board()
    path = make("a.txt", b"x")
    send, outcomes = sending(app, path)
    expect(bc.radio.on, "the radio isn't on to send")
    bc.pushes[-1].step()
    app.tick()
    expect(not bc.radio.on and bc.pushes[-1].stopped, "the radio was off before; it stayed on")
    bc.radio.on = True
    send, outcomes = sending(app, path)
    bc.pushes[-1].step()
    app.tick()
    expect(bc.radio.on, "the radio was on before; the send turned it off")


@check
def sending_leaves_the_speakers_radio_on():
    bc, app = board()
    # The Bluetooth speaker took the radio first, when it was off.
    services.take_radio("bluetooth", "btspeaker", False)
    bc.radio.on = True
    send, outcomes = sending(app, make("a.txt", b"x"))
    bc.pushes[-1].step()
    app.tick()
    expect(outcomes == [None] and bc.radio.on, "the send turned the radio off under the speaker")
    expect(services.give_radio("bluetooth", "btspeaker"), "the speaker, last, wasn't told to turn it off")


@check
def with_receive_files_on_it_sends_through_that_service():
    bc, app = board()
    svc = services.enable("btfiles", True)
    listening = bc.pushes[-1]
    send, outcomes = sending(app, make("a.txt", b"x"))
    expect(len(bc.pushes) == 1, "it made a second Object Push beside Receive files'")
    listening.step()
    app.tick()
    expect(outcomes == [None] and listening.got, "it says %r" % (outcomes,))
    expect(listening.listening and not listening.stopped, "sending stopped Receive files listening")
    services.enable("btfiles", False)
    expect(not svc.running, "Receive files didn't stop")


@check
def pull_saves_a_card_without_replacing_one_or_stopping_receive():
    bc, app = board()
    folder = btfiles.places.write_folder
    btfiles.places.write_folder = lambda kind: ROOT
    try:
        original = make("contact.vcf", b"keep")
        path = btfiles.pull_card(PHONE)
        with open(original, "rb") as f:
            expect(f.read() == b"keep")
        with open(path, "rb") as f:
            expect(f.read() == b"BEGIN:VCARD\r\nEND:VCARD\r\n")
        expect(not bc.radio.on and bc.pushes[-1].stopped)
        svc = services.enable("btfiles", True)
        push = svc.push
        btfiles.pull_card(PHONE)
        expect(len(bc.pushes) == 2 and push.listening and not push.stopped)
        before = sorted(os.listdir(ROOT))
        for addr in (PC, PHONE):
            push.truncated = addr == PHONE
            try:
                btfiles.pull_card(addr)
            except OSError:
                pass
            else:
                raise AssertionError("saved a refused or incomplete card")
        expect(sorted(os.listdir(ROOT)) == before and push.listening)
        services.enable("btfiles", False)
    finally:
        btfiles.places.write_folder = folder


@check
def a_file_too_big_isnt_read():
    bc, app = board()
    limit = btsend.MAX_BYTES
    btsend.MAX_BYTES = 16
    try:
        send, outcomes = sending(app, make("big.bin", b"z" * 17))
    finally:
        btsend.MAX_BYTES = limit
    expect(len(outcomes) == 1 and outcomes[0] and "too big" in outcomes[0], "it says %r" % (outcomes,))
    expect(not bc.pushes and not bc.radio.on, "it reached for the radio")


@check
def it_takes_files_not_folders_or_empty_ones():
    board()
    expect(btsend.takes(make("song.mp3", b"ID3")), "it doesn't take a file")
    expect(not btsend.takes(ROOT), "it takes a folder")
    expect(not btsend.takes(make("empty.txt", b"")), "it takes an empty file")
    expect(not btsend.takes(ROOT + "/gone.txt"), "it takes a file that isn't there")


@check
def the_paired_devices_are_listed_by_address():
    bc, app = board()
    found = btsend.devices()
    expect(found == [(PHONE, "9C:5F:B0:56:67:1B"), (PC, "10:20:30:40:50:60")], "listed %r" % (found,))


@check
def it_is_offered_only_where_the_board_can_send():
    try:
        from applibs.app import fileactions
    except ImportError:  # no LVGL here: nothing would show it
        return
    board()
    fileactions.unregister(btsend.LABEL)
    btsend._bits = None
    del sys.modules["btclassic"]
    try:
        import btclassic  # noqa: F401
    except ImportError:  # a desktop: nothing to send with
        expect(not btsend.offer(), "offered on a board with no btclassic")
        expect(btsend.LABEL not in fileactions.offered(), "listed with no btclassic")
    expect(btsend.offer(Btclassic()), "not offered with Object Push")
    expect(btsend.LABEL in fileactions.offered(), "not among the file actions")
    fileactions.unregister(btsend.LABEL)


# -- plants ----------------------------------------------------------------------


def _plant_radio_off():
    # Done, it turns the radio off, whoever else uses it.
    finish = btsend.Send._finish

    def off(self, why):
        finish(self, why)
        if self.bt is not None:
            self.bt.active(False)

    btsend.Send._finish = off


def _plant_trust_the_send():
    # Calls it sent as soon as the radio is quiet, whatever went.
    btsend.Send._tick = lambda self, t=None: None if self.push.busy else self._finish(None)


def _plant_second_push():
    btsend.services.get = lambda name: None


def _plant_wait_forever():
    btsend.WAIT_MS = 1 << 40


PLANTS = {
    "radio-off": (_plant_radio_off, "sending_leaves_the_speakers_radio_on"),
    "trust-the-send": (_plant_trust_the_send, "a_refusal_says_so"),
    "second-push": (_plant_second_push, "with_receive_files_on_it_sends_through_that_service"),
    "wait-forever": (_plant_wait_forever, "a_phone_that_never_answers_is_let_go"),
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
