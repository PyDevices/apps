# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Receive files service (``applibs.bt.btfiles``), on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/btfiles_contract.py
    python tests/appkit/btfiles_contract.py --plant=radio-alone   # must FAIL

A stand-in ``btclassic`` with an ``ObjectPush`` plays the board's radio. It
prints one PASS/FAIL line per check and exits non-zero on any failure.
``--plant=NAME`` breaks the service in one known way first (see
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

import os

from applibs.app import data, places, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/btfiles-data"
FOLDER = ROOT + "/received"
PUSH = 2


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
            return "test-board"
        raise ValueError(key)


class Push:
    """Shaped like btclassic's ObjectPush: one object held at a time."""

    def __init__(self, bt, max_bytes=65536):
        bt.active(True)
        self.max_bytes = max_bytes
        self.listening = False
        self.receiving = False
        self.truncated = False
        self.stopped = False
        self.held = None
        self.bits = 0

    def listen(self, on=True):
        self.listening = bool(on)

    def send_in(self, name, data, kind=None):
        """A device sends one: what the radio does. False when turned away."""
        if not self.listening or self.held is not None:
            return False
        self.truncated = len(data) > self.max_bytes
        self.held = (name, kind, data[:self.max_bytes])
        self.bits |= PUSH
        return True

    def received(self):
        item, self.held = self.held, None
        if item is not None:
            self.truncated = False
        return item

    def changes(self):
        bits, self.bits = self.bits, 0
        return bits

    def deinit(self):
        self.listening = False
        self.stopped = True


class Btclassic:
    PUSH = PUSH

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


def _empty(path):
    try:
        names = os.listdir(path)
    except OSError:
        return
    for name in names:
        os.remove(path + "/" + name)


def board():
    """A fresh pretend board: btclassic, an empty received folder, the services' state."""
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)
    except OSError:
        pass
    _empty(FOLDER)
    bc = Btclassic()
    sys.modules["btclassic"] = bc
    app = App()
    services.boot(app)
    return bc, app


def files():
    try:
        return sorted(os.listdir(FOLDER))
    except OSError:
        return []


def read(name):
    with open(FOLDER + "/" + name, "rb") as f:
        return f.read()


# -- the checks ------------------------------------------------------------------


@check
def boot_starts_nothing_and_imports_nothing():
    board()
    expect(services.get("btfiles") is None, "it started with nothing saved")
    expect("applibs.bt.btfiles" not in sys.modules, "boot imported it while it's off")


@check
def on_offers_object_push_and_off_turns_senders_away():
    bc, app = board()
    svc = services.enable("btfiles", True)
    push = bc.pushes[-1]
    expect(svc.running and push.listening, "on, the board doesn't offer Object Push")
    expect(bc.radio.on, "the radio isn't on")
    services.enable("btfiles", False)
    expect(not push.listening and push.stopped, "off, the board still offers Object Push")
    expect(not push.send_in("late.txt", b"x"), "off, a sender still got through")
    expect(not bc.radio.on, "the radio was off before; it stayed on")


@check
def a_file_lands_byte_for_byte():
    bc, app = board()
    services.enable("btfiles", True)
    push = bc.pushes[-1]
    sent = bytes(range(256)) * 300  # several chunks
    expect(push.send_in("photo.jpg", sent, "image/jpeg"), "the board turned the file away")
    app.tick(40)
    expect(files() == ["photo.jpg"], "in the folder: %r" % (files(),))
    expect(read("photo.jpg") == sent, "the saved file differs from what was sent")
    svc = services.get("btfiles")
    expect(svc.saved == 1, "saved count %r" % svc.saved)
    expect(svc.notice() == ("download_done", "photo.jpg"), "the bar shows %r" % (svc.notice(),))


@check
def a_name_sent_twice_is_kept_twice():
    bc, app = board()
    services.enable("btfiles", True)
    push = bc.pushes[-1]
    for body in (b"first", b"second", b"third"):
        push.send_in("notes.txt", body)
        app.tick(3)
    expect(files() == ["notes (2).txt", "notes (3).txt", "notes.txt"], "in the folder: %r" % (files(),))
    expect(read("notes.txt") == b"first" and read("notes (3).txt") == b"third", "a file was overwritten")


@check
def a_name_cant_leave_the_folder():
    bc, app = board()
    services.enable("btfiles", True)
    push = bc.pushes[-1]
    push.send_in("../../boot.py", b"print(1)")
    app.tick(3)
    push.send_in('C:\\Users\\a?b:"c".txt', b"x")
    app.tick(3)
    push.send_in("...", b"y")
    app.tick(3)
    expect(files() == ['a_b__c_.txt', "boot.py", "received"], "in the folder: %r" % (files(),))


@check
def a_file_cut_short_isnt_kept():
    bc, app = board()
    services.enable("btfiles", True)
    push = bc.pushes[-1]
    push.send_in("big.bin", b"z" * (push.max_bytes + 10))
    app.tick(3)
    expect(files() == [], "a cut-short file was kept: %r" % (files(),))
    shown = services.get("btfiles").notice()
    expect(shown is not None and shown[0] == "error" and "too big" in shown[1], "the bar shows %r" % (shown,))


@check
def the_speaker_off_leaves_the_radio_on():
    bc, app = board()
    # The Bluetooth speaker took the radio first, when it was off.
    services.take_radio("bluetooth", "btspeaker", False)
    bc.radio.on = True
    services.enable("btfiles", True)
    expect(not services.give_radio("bluetooth", "btspeaker"), "the speaker was told to turn the radio off")
    expect(bc.radio.on and bc.pushes[-1].listening, "Receive files lost the radio")
    services.enable("btfiles", False)
    expect(not bc.radio.on, "the last one off left the radio on")


@check
def receive_files_off_leaves_the_speakers_radio_on():
    bc, app = board()
    services.enable("btfiles", True)
    services.take_radio("bluetooth", "btspeaker", True)
    services.enable("btfiles", False)
    expect(bc.radio.on, "turning Receive files off turned the radio off under the speaker")
    expect(services.give_radio("bluetooth", "btspeaker"), "the speaker, last, wasn't told to turn it off")


@check
def it_comes_back_after_a_restart():
    bc, app = board()
    services.enable("btfiles", True)
    services._reset()
    bc2 = Btclassic()
    sys.modules["btclassic"] = bc2
    started = services.boot(App())
    expect("btfiles" in started, "started after a restart: %r" % (started,))
    expect(bc2.pushes and bc2.pushes[-1].listening, "it doesn't offer Object Push after a restart")


# -- plants ----------------------------------------------------------------------


def _module():
    import applibs.bt.btfiles

    return applibs.bt.btfiles


def _plant_radio_alone():
    # Off turns the radio off whenever it found it off, whoever else uses it.
    M = _module()
    stop = M.FileReceiver.stop

    def alone(self):
        stop(self)
        if not self.was_on:
            self.bt.active(False)

    M.FileReceiver.stop = alone


def _plant_keep_listening():
    M = _module()
    M.FileReceiver.stop = lambda self: M.services.Service.stop(self)


def _plant_overwrite():
    M = _module()
    M.free_path = lambda folder, name: folder + "/" + name


def _plant_keep_cut():
    M = _module()
    begin = M.FileReceiver._begin
    M.FileReceiver._begin = lambda self, item, cut: begin(self, item, False)


def _plant_bare_name():
    M = _module()
    M.safe_name = lambda name: name.replace("\\", "/").split("/")[-1] or "received"


PLANTS = {
    "radio-alone": (_plant_radio_alone, "receive_files_off_leaves_the_speakers_radio_on"),
    "keep-listening": (_plant_keep_listening, "on_offers_object_push_and_off_turns_senders_away"),
    "overwrite": (_plant_overwrite, "a_name_sent_twice_is_kept_twice"),
    "keep-cut": (_plant_keep_cut, "a_file_cut_short_isnt_kept"),
    "bare-name": (_plant_bare_name, "a_name_cant_leave_the_folder"),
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
    data.makedirs(FOLDER)

    # Files land in the test's folder, not the person's Documents.
    def folder(kind):
        expect(kind == "received", "it asked places for %r" % kind)
        data.makedirs(FOLDER)
        return FOLDER

    places.write_folder = folder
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
