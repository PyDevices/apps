# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Backline plays on the sound output chosen in the picker, and moves when it changes.

The app is started whole, on a display in memory, with a stand-in
``board_peripherals`` whose ``audio_out`` records the device it opens. An
output chosen before the app opens is the one it opens; another chosen while
it plays gets the box's bus, the old output is let go, and an output that
won't open leaves the old device playing. A closed app follows nothing.

    python tests/backline_output_contract.py [--plant=NAME] [--tmp FOLDER]

Needs LVGL, svgio, icons, hmilink, endpointkit, audiodsp and audioinstruments.
``--plant=NAME`` breaks one of ``PLANTS`` and a check must then fail.
"""

import os
import sys

_here = __file__
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path[:0] = [_sep.join((_dir, "..", "programs")), _sep.join((_dir, "..", "lib")), _dir]

import boarddev  # noqa: E402
from audiodev import pump  # noqa: E402
import lvgl as lv  # noqa: E402
import endpointkit  # noqa: E402
from appdev import App  # noqa: E402
from applibs.app.scope import AppScope  # noqa: E402

import _headless  # noqa: E402
import backline_bank  # noqa: E402
from backline import app, kits  # noqa: E402

PLANTS = ("deaf", "keeps-old", "drops-bus", "no-fallback")
W, H = 800, 480
RESULTS = [0, 0]
PLANT = None
TMP = "/tmp"
for arg in sys.argv[1:]:
    if arg.startswith("--plant="):
        PLANT = arg.split("=", 1)[1]
if "--tmp" in sys.argv:
    TMP = sys.argv[sys.argv.index("--tmp") + 1]
if PLANT is not None and PLANT not in PLANTS:
    raise SystemExit("no such plant: %r" % PLANT)


def check(name, ok, detail=""):
    if ok:
        RESULTS[0] += 1
        print("ok   " + name)
    else:
        RESULTS[1] += 1
        print("FAIL " + name + (": " + detail if detail else ""))


class Player:
    """What a board config's ``audio_out`` returns, recording where it plays."""

    def __init__(self, kwargs):
        self.device = kwargs.get("device")
        self.sample = None
        self.attached = False
        self.stopped = False
        self.closed = False

    def attach(self, scope):
        self.attached = True

    def detach(self):
        self.attached = False

    def play(self, sample, loop=False):
        self.sample = sample

    def stop(self):
        self.stopped = True
        self.sample = None

    def close(self):
        self.closed = True


class Peripherals:
    PERIPHERALS = ("audio_out",)
    refuse = None

    def __init__(self):
        self.opened = []

    def audio_out(self, fmt=None, **kwargs):
        if self.refuse is not None and kwargs.get("device") == self.refuse:
            raise OSError("%s is gone" % (self.refuse,))
        player = Player(kwargs)
        self.opened.append(player)
        return player


class Devices(endpointkit.Provider):
    def __init__(self, found):
        endpointkit.Provider.__init__(self, "audio.out", "host-out")
        self.found = found

    def scan(self):
        return [self.endpoint(local, label, caps=caps) for local, label, caps in self.found]


def main():
    player = Player({})
    player.pumped = True
    clock = app._clock(player)
    if pump.available("now"):
        check("the pump times a pumped output", clock is pump.now)
    else:
        check("the wall clock times an output without a pump clock", clock() >= 0)
    _headless.display(W, H)
    bp = Peripherals()
    sys.modules["board_peripherals"] = bp
    R = endpointkit.registry
    R.register(Devices([
        ("default", "System default", {"device": None}),
        ("spk", "Speakers", {"device": "Speakers"}),
        ("usb", "USB Headset", {"device": "USB Headset"}),
        ("gone", "Unplugged", {"device": "Unplugged"}),
    ]))
    if PLANT == "deaf":
        real_follow = AppScope.follow
        AppScope.follow = lambda self, kind, callback, registry=None: []
    folder = TMP + "/backline-output"
    try:
        os.mkdir(folder)
    except OSError:
        pass
    boarddev.env_set("APPKIT_DATA", folder)
    kits.data_folder = folder

    scope = AppScope(App(), "backline")
    scope.root = lv.obj(lv.screen_active())
    scope.root.set_size(W, H)
    scope.size = (W, H)
    scope.rect = (0, 0, W, H)
    scope.every = lambda ms=None, callback=None, period=None, name=None: None
    scope.after = lambda ms, callback=None, name=None: None

    R.select("audio.out", "host-out:spk")
    app.start(scope)
    check("Backline opens the output chosen before it started",
          len(bp.opened) == 1 and bp.opened[0].device == "Speakers",
          "opened %r" % ([p.device for p in bp.opened],))
    first = bp.opened[0]
    bus = first.sample
    check("the box's bus plays on it", bus is not None and bus is app.state["box"].bus.output)

    if PLANT == "keeps-old":
        Player.close = lambda self: None
    if PLANT == "drops-bus":
        Player.play = lambda self, sample, loop=False: None
    R.select("audio.out", "host-out:usb")
    now = bp.opened[-1]
    check("another output chosen while it plays opens there", now is not first and now.device == "USB Headset",
          "opened %r" % ([p.device for p in bp.opened],))
    check("the bus plays on the new output, looping", now.sample is bus and now.attached)
    check("the old output is stopped and let go", first.stopped and first.closed and not first.attached)
    check("the app's state holds the new output", app.state["out"] is now)

    # An output that won't open: the old device plays on, and the app says why.
    bp.refuse = "Unplugged"
    if PLANT == "no-fallback":
        real_open = bp.audio_out
        bp.audio_out = lambda fmt=None, **kw: (_ for _ in ()).throw(OSError("no outputs")) if bp.opened[-1].closed else real_open(fmt, **kw)
    opened = len(bp.opened)
    R.select("audio.out", "host-out:gone")
    back = bp.opened[-1]
    check("an output that won't open leaves the old device playing again",
          len(bp.opened) == opened + 1 and back.device == "USB Headset" and back.sample is bus,
          "opened %r" % ([p.device for p in bp.opened[opened:]],))
    bp.refuse = None
    opened = len(bp.opened)
    R.select("audio.out", None)
    check("the system default again", bp.opened[-1].device is None and bp.opened[-1].sample is bus,
          "opened %r, sample %r" % ([p.device for p in bp.opened[opened:]], bp.opened[-1].sample is bus))

    last = bp.opened[-1]
    scope.close()
    check("closing stops and closes the output", last.stopped and last.closed)
    opened = len(bp.opened)
    R.select("audio.out", "host-out:spk")
    check("a closed Backline doesn't follow", len(bp.opened) == opened)
    print("%d passed, %d failed" % (RESULTS[0], RESULTS[1]))
    if RESULTS[1]:
        sys.exit(1)


main()
