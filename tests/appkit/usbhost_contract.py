# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's connections and the board's USB host port: which boards the
Shell starts the port on, and that the Shell and an appdev App each
registering it leaves it registered once.

    python -m unittest discover -s tests/appkit -p test_usbhost.py

The stand-in is the firmware's ``_usbhost`` C module, so omnipython's real
``usb.core``, ``usbdev.host.endpoints`` and ``usbdev.host.hid`` run on top of it:
keyboards and mice are plugged in and pulled out by changing its list and
counters, and type or move by queueing boot-protocol reports on their
interrupt endpoint.
``USBHOST_USB_TREE`` holds those three modules in one ``usb`` package, and
``USBHOST_ENDPOINTKIT`` is the folder endpointkit is in; test_usbhost.py
sets both. ``USBHOST_PLANT=<name>`` breaks the bridge one way from `PLANTS`,
and the checks must then fail. Exits 1 if a check fails, 2 if LVGL or the
USB packages aren't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
_TREE = os.getenv("USBHOST_USB_TREE")
_ENDPOINTKIT = os.getenv("USBHOST_ENDPOINTKIT")
if not _TREE or not _ENDPOINTKIT:
    print("can't run the USB host checks: USBHOST_USB_TREE and USBHOST_ENDPOINTKIT aren't set")
    sys.exit(2)
# lib first: tests/appkit would hide the real applibs.app.
sys.path[:0] = [_ROOT + "/lib", _TESTS, _TREE, _ENDPOINTKIT]
# usb.util imports micropython's const: on CPython, omnipython's stand-in.
if os.getenv("USBHOST_UTILS"):
    sys.path.append(os.getenv("USBHOST_UTILS"))

try:
    import lvgl as lv
except ImportError as e:
    print("can't run the USB host checks:", e)
    sys.exit(2)

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


# -- the stand-in host port -------------------------------------------------------


def _utf16(text):
    out = bytearray([2 + 2 * len(text), 3])
    for c in text:
        out += bytes([ord(c) & 0xFF, ord(c) >> 8])
    return bytes(out)


def _config(*parts):
    blob = bytes([9, 2, 0, 0, 1, 1, 0, 0x80, 50]) + b"".join(parts)
    return blob[:2] + bytes([len(blob) & 0xFF, len(blob) >> 8]) + blob[4:]


# A boot keyboard: interface 0, HID class, boot subclass, keyboard protocol,
# a 65-byte report descriptor and an 8-byte interrupt IN endpoint.
BOOT_KEYBOARD = _config(bytes([9, 4, 0, 0, 1, 3, 1, 1, 0]), bytes([9, 0x21, 0x11, 1, 0, 1, 0x22, 65, 0]),
                        bytes([7, 5, 0x81, 3, 8, 0, 10]))
# A boot mouse: the same, with the mouse protocol and a 4-byte endpoint.
BOOT_MOUSE = _config(bytes([9, 4, 0, 0, 1, 3, 1, 2, 0]), bytes([9, 0x21, 0x11, 1, 0, 1, 0x22, 52, 0]),
                     bytes([7, 5, 0x81, 3, 4, 0, 10]))


class Keyboard:
    def __init__(self, pid, product, config=BOOT_KEYBOARD):
        self.vid, self.pid, self.product = 0x03F0, pid, product
        self.config = config
        self.reports = []
        self.stalled = False

    def device_descriptor(self):
        return bytes([18, 1, 0, 2, 0, 0, 0, 64, self.vid & 0xFF, self.vid >> 8, self.pid & 0xFF, self.pid >> 8,
                      0, 1, 0, 2, 0, 1])


class FakeUsbHost:
    """What usb.core calls on the firmware's _usbhost."""

    def __init__(self):
        self.running = False
        self.attaches = self.detaches = 0
        self.devices = {}   # id -> Keyboard
        self.claimed = {}   # id -> interfaces claimed
        self._next = 1
        self.polls = 0
        self.starts = []    # full_speed of each start
        self.no_host = False
        self.busy = False
        self.attempts = 0

    def plug(self, kb):
        dev_id = self._next
        self._next += 1
        self.devices[dev_id] = kb
        self.claimed[dev_id] = set()
        self.attaches += 1
        return dev_id

    def pull(self, dev_id):
        del self.devices[dev_id]
        self.detaches += 1

    def _dev(self, dev_id):
        if dev_id not in self.devices:
            raise OSError(19, "no such device")
        return self.devices[dev_id]

    # -- _usbhost's own calls

    def host_start(self, classes, full_speed=False):
        self.attempts += 1
        if self.busy:
            raise OSError(16, "a USB host is using this port")
        self.running = True
        self.starts.append(full_speed)

    def host_stop(self):
        self.running = False

    def host_stats(self):
        if self.no_host:
            return None
        return (self.running, self.attaches, self.detaches, 0, len(self.devices), 1)

    def host_devices(self):
        return tuple((i, k.vid, k.pid, None, None, {"hid"}, "full") for i, k in self.devices.items())

    def host_desc(self, dev_id):
        return self._dev(dev_id).config

    def host_ctrl(self, dev_id, setup, buf, timeout):
        kb = self._dev(dev_id)
        request_type, request, value = setup[0], setup[1], setup[2] | setup[3] << 8
        if request != 6:
            return 0   # SET_PROTOCOL, SET_IDLE, CLEAR_FEATURE
        kind, number = value >> 8, value & 0xFF
        if request_type == 0x80 and kind == 1:
            reply = kb.device_descriptor()
        elif request_type == 0x80 and kind == 3:
            reply = {0: bytes([4, 3, 9, 4]), 2: _utf16(kb.product)}[number]
        else:
            raise OSError(32, "stall")
        n = min(len(reply), len(buf))
        buf[:n] = reply[:n]
        return n

    def host_claim(self, dev_id, interface, alternate=0):
        self._dev(dev_id)
        fresh = interface not in self.claimed[dev_id]
        self.claimed[dev_id].add(interface)
        return fresh

    def host_release(self, dev_id, interface):
        self.claimed[dev_id].discard(interface)
        self._dev(dev_id)

    def host_poll(self, dev_id, endpoint, buf):
        self.polls += 1
        kb = self._dev(dev_id)
        if kb.stalled:
            raise OSError(32, "stall")
        if not kb.reports:
            return 0
        report = kb.reports.pop(0)
        buf[: len(report)] = report
        return len(report)

    def host_xfer(self, dev_id, endpoint, buf, timeout, raise_on_timeout=True):
        return self.host_poll(dev_id, endpoint, buf)


fake = FakeUsbHost()
sys.modules["_usbhost"] = fake

try:
    import endpointkit
    import usb.core
    from usbdev.host import endpoints
except ImportError as e:
    print("can't run the USB host checks:", e)
    sys.exit(2)

from applibs.app import connections  # noqa: E402

# -- plants -------------------------------------------------------------------


def _plant_s3_takes_the_port():
    connections.USB_HOST_APART["ESP32S3"] = False


def _plant_registers_twice():
    connections._usb_registered = lambda registry, endpoints: False


def _plant_takes_the_busy_port():
    start = fake.host_start

    def ignore_busy(*args, **kwargs):
        fake.busy = False
        return start(*args, **kwargs)

    fake.host_start = ignore_busy


PLANTS = {
    "s3_takes_the_port": _plant_s3_takes_the_port,
    "registers_twice": _plant_registers_twice,
    "takes_the_busy_port": _plant_takes_the_busy_port,
}
plant = os.getenv("USBHOST_PLANT")
if plant:
    PLANTS[plant]()

# -- which boards the Shell registers the host port on (connections.usb_host) -----------


def usb_host_on(machine, board=True, running=False):
    """`connections.usb_host` on a pretend board: whether it registered, and
    the full_speed of each host start it made."""
    usb.core.stop()
    if running:
        usb.core.start()
    del fake.starts[:]
    del connections._usb[:]
    connections._board = lambda: board
    connections._machine = lambda: machine
    ok = connections.usb_host(endpointkit.Registry())
    return ok, list(fake.starts)


check(usb_host_on("ESP32P4", board=False) == (False, []), "a computer: the host port is left alone")
check(usb_host_on("ESP32P4") == (True, [False]), "an ESP32-P4: registered, the host started at high speed")
check(usb_host_on("ESP32S31") == (True, [False]), "an ESP32-S31: the same")
check(usb_host_on("STM32H747") == (True, [True]), "the GIGA: started at full speed, all its port does")
check(usb_host_on("ESP32S3") == (False, []), "an ESP32-S3, whose host would take the REPL's port: left alone")
check(usb_host_on("ESP32S3", running=True) == (True, []), "unless something started it: registered, not restarted")


class _BoardConfig:
    usb_host_port = True


sys.modules["board_config"] = _BoardConfig
check(usb_host_on("ESP32S3") == (True, [False]), "an S3 whose board config frees its host port: started")
_BoardConfig.usb_host_port = "full_speed"
check(usb_host_on("ESP32S3") == (True, [True]), "usb_host_port full_speed: started at full speed")
_BoardConfig.usb_host_port = False
check(usb_host_on("ESP32P4") == (False, []), "a P4 whose board config keeps its host port: left alone")
for invalid, running in (("fullspeed", False), (1, False), (0, False), (None, False), ("fullspeed", True)):
    _BoardConfig.usb_host_port = invalid
    try:
        usb_host_on("ESP32P4", running=running)
    except ValueError as exc:
        check("usb_host_port" in str(exc) and not fake.starts,
              "invalid usb_host_port %r is explained with running=%r" % (invalid, running))
    else:
        check(False, "invalid usb_host_port %r raises ValueError with running=%r" % (invalid, running))
del sys.modules["board_config"]
fake.no_host = True
check(usb_host_on("ESP32P4") == (False, []), "firmware without a USB host: nothing")
fake.no_host = False
check(connections.usb_host() is False and fake.starts == [], "asked again, it answers the same and starts nothing")

fake.busy = True
attempts = fake.attempts
check(not connections.usb_host_status(), "status is empty until a start is refused")
check(fake.attempts == attempts, "reading status leaves the port alone")
check(usb_host_on("ESP32P4") == (False, []), "a USB host using the P4's host controller keeps its port")
waiting = endpointkit.Registry()
check(connections.usb_host_ours(), "the board still allows a retry")
check(not connections.usb_host(waiting) and not waiting.providers(), "a second look leaves the host off")
check(fake.attempts == attempts + 2, "both looks tried to start")
check("USB host is using this port" in connections.usb_host_status(), "Connections explains why the host is off")
check(connections._USB_HOST_KINDS == endpoints.KINDS, "the kinds it speaks for are the ones a USB device can serve")
check(connections.usb_host_status("keys") and not connections.usb_host_status("assistant"),
      "it speaks only for the kinds a USB device can serve")
fake.busy = False
check(connections.usb_host_status() != "", "status keeps the last refusal until a start succeeds")
check(connections.usb_host(waiting) and fake.starts == [False], "the next look can start after the USB host disconnects")
check(not connections.usb_host_status(), "status clears after the start succeeds")

fake.busy = True
check(usb_host_on("ESP32P4") == (False, []), "another refusal restores the status")
fake.busy = False
usb.core.start()
check(not connections.usb_host_status(), "status also clears when a different caller starts the host")

# -- registered first by an appdev App ---------------------------------------------------
# An App on the board follows the host port's mice and keyboards, and
# registers the port itself when it looks before the Shell does.

usb.core.stop()
del connections._usb[:]
connections._machine = lambda: "ESP32P4"
first = endpointkit.Registry()
usb.core.start()
endpoints.register(first, start=False)
before = len(first.providers())
try:
    ok = connections.usb_host(first)
    err = None
except Exception as e:  # noqa: BLE001 - the check says which errors are wrong
    ok, err = False, e
check(err is None and ok, "the Shell's usb_host after the App's: registered, nothing raised: %r" % (err,))
after = len(first.providers())
check(after == before, "and the port's providers are there once: %d, then %d" % (before, after))

print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
