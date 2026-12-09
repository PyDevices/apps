# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""appkit's btinput on real LVGL with no window: a Bluetooth keyboard chosen
in the picker types into the focused field, and a mouse taps a button.

    python -m unittest discover -s tests/appkit -p test_btinput.py

The stand-in is btclassic's ``Bluetooth`` and ``HIDHost``, so omnipython's
real ``bthid`` runs on top of it, with bledev's report decoder: a keyboard is
found by a scan, paired, chosen, and types by queueing its input reports.
``BTINPUT_OMNIPYTHON_LIB`` is omnipython's ``lib`` and ``BTINPUT_ENDPOINTKIT``
the folder endpointkit is in; test_btinput.py sets both.
``BTINPUT_PLANT=<name>`` breaks the bridge one way from `PLANTS`, and the
checks must then fail. Exits 1 if a check fails, 2 if LVGL or bthid isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
_LIB = os.getenv("BTINPUT_OMNIPYTHON_LIB")
_ENDPOINTKIT = os.getenv("BTINPUT_ENDPOINTKIT")
if not _LIB or not _ENDPOINTKIT:
    print("can't run the btinput checks: BTINPUT_OMNIPYTHON_LIB and BTINPUT_ENDPOINTKIT aren't set")
    sys.exit(2)
# lib first: tests/appkit would hide the real appkit.
sys.path[:0] = [_ROOT + "/lib", _TESTS, _ENDPOINTKIT, _LIB]

try:
    import lvgl as lv

    import bthid
except ImportError as e:
    print("can't run the btinput checks:", e)
    sys.exit(2)

import endpointkit  # noqa: E402
from bledev import hid  # noqa: E402

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


# -- the stand-in btclassic ---------------------------------------------------------


class Radio:
    def __init__(self, bc):
        self.bc = bc
        self.on = False

    def active(self, on=None):
        if on is not None:
            self.on = on
        return self.on

    def inquiry(self, ms=10240):
        pass

    def inquiring(self):
        return False

    def found(self):
        return list(self.bc.nearby)


class Host:
    def __init__(self, bc):
        self.connected = False
        self.peer = None
        self.descriptor = None
        self.reports = []
        bc.host = self

    def connect(self, addr=None, *, boot=False):
        # It answers at once, with a keyboard and mouse's report map.
        self.connected = True
        self.peer = bytes(addr)
        self.descriptor = hid.KEYBOARD_MAP + hid.MOUSE_MAP

    def disconnect(self):
        self.connected = False
        self.peer = None

    def read(self):
        return self.reports.pop(0) if self.reports else None

    def deinit(self):
        self.disconnect()


class Classic:
    def __init__(self):
        self.nearby = []
        self.radio = None
        self.host = None
        me = self

        class Bluetooth:
            def __new__(cls):
                if me.radio is None:
                    me.radio = Radio(me)
                return me.radio

        class HIDHost:
            def __new__(cls, bt):
                return Host(me)

        self.Bluetooth = Bluetooth
        self.HIDHost = HIDHost


import _headless  # noqa: E402
from appkit import btinput, keys  # noqa: E402
from appkit.btinput import BtInput  # noqa: E402

# -- plants -------------------------------------------------------------------


class _Mute:
    @staticmethod
    def hid_key(usage, modifiers=0):
        return None


def _plant_drops_keys():
    btinput.keys = _Mute


def _plant_always_reading():
    BtInput.in_use = lambda self: True


def _plant_no_shift():
    btinput.hid_modifiers = lambda mod: 0


def _plant_click_lost():
    # Only the last button state of a read reaches LVGL, so a quick click is lost.
    real = BtInput._point

    def point(self, moves):
        real(self, moves)
        pending = self.pointer._pending
        if pending:
            pending[:] = [pending[-1]]

    BtInput._point = point


def _plant_moves_lost():
    BtInput._point = lambda self, moves: setattr(self, "pointer", self.pointer or btinput.Pointer())


PLANTS = {
    "drops_keys": _plant_drops_keys,
    "always_reading": _plant_always_reading,
    "no_shift": _plant_no_shift,
    "click_lost": _plant_click_lost,
    "moves_lost": _plant_moves_lost,
}
plant = os.getenv("BTINPUT_PLANT")
if plant:
    PLANTS[plant]()

# -- helpers -------------------------------------------------------------------------

SHIFT = 0x02
USAGE = {"h": 0x0B, "i": 0x0C, "!": 0x1E}


def type_on(host, text):
    """Queue the reports a keyboard sends for *text*: each key down, then all keys up."""
    for ch in text:
        mods = SHIFT if ch.isupper() or ch == "!" else 0
        host.reports.append(bytes([hid.KEYBOARD_ID, mods, 0, USAGE[ch.lower()], 0, 0, 0, 0, 0]))
        host.reports.append(bytes([hid.KEYBOARD_ID]) + bytes(8))


def move(host, dx, dy, buttons=0):
    host.reports.append(bytes([hid.MOUSE_ID, buttons, dx & 0xFF, dy & 0xFF, 0]))


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


# -- a field, a button, a registry and a keyboard -----------------------------------

_headless.display(480, 320)
scr = lv.obj(None)
lv.screen_load(scr)
group = lv.group_create()
group.set_default()
field = lv.textarea(scr)
field.set_one_line(True)
field.align(lv.ALIGN.TOP_LEFT, 10, 10)
group.add_obj(field)
keys.attach(field)
lv.group_focus_obj(field)
clicks = []
button = lv.button(scr)
button.set_size(100, 60)
button.align(lv.ALIGN.CENTER, 0, 0)   # the pointer starts in the middle of the screen
button.add_event_cb(lambda e: clicks.append(1), lv.EVENT.CLICKED, None)

bc = Classic()
reg = endpointkit.Registry()
del bthid._providers[:]
del bthid._links[:]
bthid.register(reg, classic=bthid.ClassicLink(bc), ble=False)
reading = BtInput(reg, look_ms=None)
check(reading._timer is None, "nothing chosen: nothing is read")

KB = bytes.fromhex("a1b2c3d4e5f6")
bc.nearby = [(KB, "Desk keys", 0x0025C0, -50)]   # a keyboard with a pointing device
reg.refresh("keys")
reg.poll()
ep = reg.pair("bt-keys:a1b2c3d4e5f6")
reg.select("keys", ep.id)
reg.poll()
check(reg.find(ep.id).state == endpointkit.CONNECTED, "the keyboard is paired and connected")
check(reading._timer is not None, "a keyboard chosen: it's read")

keys.show(field)
settle()
check(keys.is_shown(), "the on-screen keyboard is open on the field")
type_on(bc.host, "Hi!")
settle()
check(field.get_text() == "Hi!", "the Bluetooth keyboard types into the focused field: %r" % (field.get_text(),))
check(not keys.is_shown(), "and the on-screen keyboard closes when it does")

# Its touchpad isn't chosen, so it moves nothing.
move(bc.host, 10, 10)
settle()
check(reading.pointer is None, "a pointer not chosen draws no pointer")

reg.select("pointer", "bt-pointer:a1b2c3d4e5f6", confirm=True)
move(bc.host, -3, 0)
settle()
check(reading.pointer is not None and reading.pointer.x == 237 and reading.pointer.y == 160,
      "the chosen pointer moves from the middle: %r" % ((reading.pointer and (reading.pointer.x, reading.pointer.y)),))
move(bc.host, 0, 0, buttons=1)
move(bc.host, 0, 0, buttons=0)
settle()
check(clicks == [1], "a click under the pointer taps the button: %r" % (clicks,))

reg.select("keys", None)
reg.select("pointer", None)
check(reading._timer is None, "nothing chosen again: reading stops")
check(reading.pointer.cursor.has_flag(lv.obj.FLAG.HIDDEN), "and the pointer hides")
field.set_text("")
type_on(bc.host, "hi")
settle()
check(field.get_text() == "", "a keyboard not chosen types nothing: %r" % (field.get_text(),))

reading.close()
print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
