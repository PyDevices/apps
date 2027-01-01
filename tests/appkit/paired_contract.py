# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' paired devices card, on real LVGL with no window, and what the
board is to a phone or computer on the Bluetooth and USB pages.

A stand-in ``btclassic`` holds the board's Bluetooth Classic pairings and a
stand-in ``bledev.security`` its Bluetooth LE ones. The card lists them, and
its Forget asks first, then forgets the one device it was asked about.

    python tests/appkit/paired_contract.py
    micropython tests/appkit/paired_contract.py
    python tests/appkit/paired_contract.py --plant=forget-all   # must FAIL

It prints one PASS/FAIL line per check and exits 1 on any failure, 2 if
something it needs isn't there. ``--plant=NAME`` breaks the card in one
known way first (see ``PLANTS``), and the check that guards against it must
fail.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
sys.path.insert(0, _HERE)
import _omnilib  # noqa: E402

_LIB = _omnilib.find(_ROOT)
_OMNI = _up(_LIB)
# lib first: tests/appkit would hide the real applibs.app.
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS, _ROOT,
          _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(4, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))   # ttfio over freetype-py
sys.path[:0] = _PATHS


class _Module:
    pass


# No display driver, BOOT button or battery: only the display made here.
sys.modules["board_config"] = _Module()
sys.modules["board_peripherals"] = _Module()
wm = _Module()
wm.power_save = lambda: False
wm._settings = lambda: {}
wm._bluetooth_on = lambda: False
sys.modules["wifi_manager"] = wm

try:
    import boarddev  # noqa: F401
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the paired devices checks:", e)
    sys.exit(2)

import _headless  # noqa: E402

_headless.display(480, 320)

S21 = bytes([0x9C, 0x5F, 0xB0, 0x56, 0x67, 0x1B])
PC = bytes([0xE0, 0x8F, 0x4C, 0xAC, 0xF9, 0xFD])

# -- the pretend board -----------------------------------------------------------


class Radio:
    """btclassic's Bluetooth: the pairings it keeps."""

    def __init__(self, paired):
        self.kept = list(paired)
        self.unpaired = []
        self.off = False
        self.fails = None  # an error paired() raises with the radio on

    def active(self):
        return not self.off

    def paired(self):
        if self.off:
            raise OSError("btclassic: not connected")
        if self.fails is not None:
            raise self.fails
        return list(self.kept)

    def unpair(self, addr=None):
        self.unpaired.append(addr)
        if addr is None:
            self.kept = []
        elif addr in self.kept:
            self.kept.remove(addr)


class Security:
    """bledev.security: peer addresses and per-peer forgetting."""

    def __init__(self, peers):
        self.peers = list(peers)
        self.forgot = []

    def bond_addresses(self):
        return self.peers[:]

    def forget(self, address=None):
        self.forgot.append(address)
        if address is None:
            self.peers.clear()
        else:
            self.peers.remove(address)


class Sink:
    def __init__(self, peer, name):
        self.peer = peer
        self.peer_name = name


class Speaker:
    def __init__(self, sink):
        self.sink = sink


class Timer:
    def __init__(self, cb):
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class Scope:
    def __init__(self):
        self.root = lv.obj(lv.screen_active())
        self.root.set_size(480, 320)
        self.timers = []

    def every(self, ms, cb):
        t = Timer(cb)
        self.timers.append(t)
        return t

    def tick(self):
        for t in self.timers:
            if t.running:
                t.cb(t)


def board(classic=(), le=None, speaker=None):
    """A pretend board: its Bluetooth Classic pairings, its Bluetooth LE bond
    addresses (None for no BLE), and the speaker's sink (None when it's off)."""
    radio = Radio(classic) if classic is not None else None
    bc = _Module()
    bc.Bluetooth = lambda: radio
    if classic is None:
        sys.modules.pop("btclassic", None)
    else:
        sys.modules["btclassic"] = bc
    sec = Security(le) if le is not None else None
    if sec is None:
        sys.modules.pop("bluetooth", None)
    else:
        sys.modules["bluetooth"] = _Module()
        pkg = _Module()
        pkg.security = sec
        sys.modules["bledev"] = pkg
        sys.modules["bledev.security"] = sec
    services.get = lambda name: Speaker(speaker) if name == "btspeaker" and speaker is not None else None
    return radio, sec


import apps.settings as settings  # noqa: E402
import apps.settings.bluetooth as page  # noqa: E402
import apps.settings.usb  # noqa: E402, F401  registers the USB page's card
import endpointkit  # noqa: E402
from endpointkit import device  # noqa: E402
from apps.settings import pages  # noqa: E402
from applibs.app import services  # noqa: E402
from applibs.ui import picker  # noqa: E402

TESTS = []


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


def walk(obj, cls, out=None):
    out = [] if out is None else out
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.check_type(cls):
            out.append(c)
        walk(c, cls, out)
    return out


def texts(obj):
    return [c.get_text() for c in walk(obj, lv.label_class)]


def button(obj, text):
    for c in walk(obj, lv.label_class):
        if c.get_text() == text:
            return c.get_parent()
    return None


def click(obj):
    obj.send_event(lv.EVENT.CLICKED, None)


def shown(scope):
    """Settings' Bluetooth page as built now: its card on a fresh column."""
    scope.root.clean()
    scope.timers[:] = []
    col = lv.obj(scope.root)
    for card in pages.cards("Bluetooth"):
        if card is page.paired_card:
            return card(scope, col)
    return None


def rows(card):
    """Each row's name: the labels beside a Forget."""
    out = []
    for b in walk(card, lv.button_class):
        if texts(b) == ["Forget"]:
            out.append(texts(b.get_parent())[0])
    return out


def question(scope):
    for i in range(scope.root.get_child_count()):
        child = scope.root.get_child(i)
        if button(child, "Cancel") and button(child, "Forget"):
            return child
    return None


# -- the checks ------------------------------------------------------------------


@check
def each_device_is_listed_the_speakers_phone_by_name():
    board(classic=[S21, PC], speaker=Sink(S21, "Galaxy S21 5G"))
    scope = Scope()
    card = shown(scope)
    expect(card is not None, "the Bluetooth page has no paired devices card")
    got = rows(card)
    expect(got == ["Galaxy S21 5G", "E0:8F:4C:AC:F9:FD"], "rows: %r" % (got,))


@check
def forget_asks_first_and_cancel_keeps_it():
    radio, _ = board(classic=[S21, PC])
    scope = Scope()
    card = shown(scope)
    click(button(card, "Forget"))
    box = question(scope)
    expect(box is not None, "Forget forgot without asking")
    expect(radio.unpaired == [], "it forgot before the answer: %r" % (radio.unpaired,))
    expect(any(t.startswith("Forget 9C:5F:B0:56:67:1B") for t in texts(box)), "the question: %r" % (texts(box),))
    click(button(box, "Cancel"))
    expect(question(scope) is None, "Cancel left the question open")
    expect(radio.unpaired == [] and rows(card) == ["9C:5F:B0:56:67:1B", "E0:8F:4C:AC:F9:FD"],
           "Cancel forgot: %r" % (radio.unpaired,))


@check
def forget_forgets_that_one_only():
    radio, _ = board(classic=[S21, PC])
    scope = Scope()
    card = shown(scope)
    forgets = [b for b in walk(card, lv.button_class) if texts(b) == ["Forget"]]
    click(forgets[1])
    click(button(question(scope), "Forget"))
    expect(radio.unpaired == [PC], "unpaired: %r" % (radio.unpaired,))
    expect(radio.kept == [S21], "still paired: %r" % (radio.kept,))
    expect(rows(card) == ["9C:5F:B0:56:67:1B"] and question(scope) is None, "the card shows %r" % (rows(card),))


@check
def bluetooth_le_forgets_only_the_selected_peer():
    radio, sec = board(classic=[S21], le=[S21, PC])
    scope = Scope()
    card = shown(scope)
    expect(rows(card) == ["9C:5F:B0:56:67:1B", "9C:5F:B0:56:67:1B (Bluetooth LE)",
                          "E0:8F:4C:AC:F9:FD (Bluetooth LE)"], "rows: %r" % (rows(card),))
    forgets = [b for b in walk(card, lv.button_class) if texts(b) == ["Forget"]]
    click(forgets[1])
    expect(sec.forgot == [], "it forgot before the answer: %r" % (sec.forgot,))
    click(button(question(scope), "Forget"))
    expect(sec.forgot == [S21] and radio.unpaired == [], "forgot %r, unpaired %r" % (sec.forgot, radio.unpaired))
    expect(rows(card) == ["9C:5F:B0:56:67:1B", "E0:8F:4C:AC:F9:FD (Bluetooth LE)"],
           "rows: %r" % (rows(card),))


@check
def bluetooth_le_forget_reports_a_missing_pairing_store():
    board(classic=None)
    try:
        page.forget(page.LE, PC)
    except OSError as error:
        expect(str(error) == "Bluetooth LE pairings are unavailable", "it said %r" % (error,))
    else:
        raise AssertionError("Forget reported success without a Bluetooth LE pairing store")


@check
def a_device_paired_elsewhere_shows_while_you_look():
    radio, _ = board(classic=[PC])
    scope = Scope()
    card = shown(scope)
    radio.kept.append(S21)  # the phone pairs from its own settings
    scope.tick()
    expect(rows(card) == ["E0:8F:4C:AC:F9:FD", "9C:5F:B0:56:67:1B"], "rows: %r" % (rows(card),))


@check
def a_radio_read_error_while_looking_keeps_the_last_list():
    radio, _ = board(classic=[S21])
    scope = Scope()
    card = shown(scope)
    radio.fails = OSError()
    scope.tick()
    expect("Can't read Bluetooth pairings: OSError" in texts(card), "it shows %r" % (texts(card),))
    expect(rows(card) == ["9C:5F:B0:56:67:1B"], "it lost the last known pairing")
    radio.fails = None
    scope.tick()
    expect("Can't read Bluetooth pairings: OSError" not in texts(card), "the error stayed after recovery")
    scope.root.delete()


@check
def nothing_paired_says_how_to_pair():
    board(classic=[])
    scope = Scope()
    card = shown(scope)
    expect(rows(card) == [] and any(t.startswith("Nothing is paired") for t in texts(card)), "it shows %r" % (texts(card),))


@check
def a_radio_that_is_off_has_nothing_paired():
    radio, _ = board(classic=[S21])
    radio.off = True
    scope = Scope()
    card = shown(scope)
    expect(card is not None and rows(card) == [], "rows: %r" % (rows(card) if card is not None else None,))
    expect(any(t.startswith("Nothing is paired") for t in texts(card)), "it shows %r" % (texts(card),))
    radio.off = False
    scope.tick()
    expect(rows(card) == ["9C:5F:B0:56:67:1B"], "the radio came on: %r" % (rows(card),))


def _failing(error):
    def card(scope, parent):
        pages.box(parent, "Broken")
        raise error

    return card


def settings_page(*extra):
    """Settings' Bluetooth page as the View draws it, with *extra* cards ahead
    of the registered ones. Returns the page's column."""
    listed = pages._cards["Bluetooth"]
    before = listed[:]
    listed[:0] = [(fn, None) for fn in extra]
    scope = Scope()
    scope.launcher = None
    scope.rect = None
    try:
        view = settings.View(scope, lv.obj(scope.root), 480, 320, at="Bluetooth")
    finally:
        listed[:] = before
    return view.body


@check
def one_card_failing_leaves_the_rest_of_the_page():
    board(classic=[S21])
    body = settings_page(_failing(OSError("bus off")))
    said = texts(body)
    expect("Unavailable" in said and any("bus off" in t for t in said), "no error card: %r" % (said,))
    expect("Paired devices" in said, "the page stopped at the failing card: %r" % (said,))
    expect("Broken" not in said, "the failed card's half-drawn title stayed: %r" % (said,))


@check
def an_error_that_is_not_the_radio_being_off_shows_unavailable():
    radio, _ = board(classic=[S21])
    radio.fails = OSError(12, "ENOMEM")
    said = texts(settings_page())
    expect("Unavailable" in said, "no error card: %r" % (said,))
    expect(not any(t.startswith("Nothing is paired") for t in said), "it said nothing is paired: %r" % (said,))


@check
def a_programming_error_is_not_swallowed():
    board(classic=[S21])
    try:
        settings_page(_failing(AttributeError("oops")))
    except AttributeError:
        return
    raise AssertionError("an AttributeError in a card was hidden")


@check
def the_page_draws_with_the_radio_off():
    radio, _ = board(classic=[S21])
    radio.off = True
    said = texts(settings_page())
    expect("Paired devices" in said and "Unavailable" not in said, "page: %r" % (said,))


@check
def no_bluetooth_no_card():
    board(classic=None)
    expect(page.paired_card not in pages.cards("Bluetooth"), "a board without Bluetooth shows the card")


@check
def the_card_stops_looking_when_it_goes():
    board(classic=[S21])
    scope = Scope()
    card = shown(scope)
    click(button(card, "Forget"))
    card.delete()
    expect(not scope.timers[0].running, "its timer runs on after the card is gone")
    expect(question(scope) is None, "its question stayed open")


class BoardAs(endpointkit.Provider):
    """The board as a keyboard, mouse or gamepad over one transport."""

    def scan(self):
        if self.transport == "usb":
            return [self.endpoint("0", self.name, caps={"device_name": "USB port"}, device="usb:local")]
        return [self.endpoint("0", self.name)]


def offers(*transports):
    """Settings' registry, with the board as a keyboard, mouse and gamepad
    over each of *transports*."""
    reg = endpointkit.Registry()
    for kind in ("keys.out", "pointer.out", "gamepad.out"):
        device.add(kind)
        for t in transports:
            provider = BoardAs(kind, device.provider_name(t, kind))
            if t == "usb":
                provider.transport = t
                provider.role = endpointkit.OFFER
            reg.register(provider)
    reg.refresh()
    pages._registry = lambda: reg
    return reg


@check
def bluetooth_le_input_without_a_bond_is_listed_and_can_be_forgotten():
    from endpointkit.providers import bthid

    class Remembered(bthid.Link):
        prefix = "ble"

    radio, sec = board(classic=[], le=[])
    reg = offers()
    link = Remembered()
    key = "e08f4cacf9fd"
    link.learn(key, "Desk keyboard", ["keys"], paired=True)
    link.learn("9c5fb056671b", "Nearby keyboard", ["keys"])
    bthid.register(reg, classic=False, ble=link)
    scope = Scope()
    try:
        card = shown(scope)
        expect(rows(card) == ["Desk keyboard (Bluetooth LE)"], "rows: %r" % (rows(card),))
        sec.peers.append(PC)
        scope.tick()
        expect(rows(card) == ["E0:8F:4C:AC:F9:FD (Bluetooth LE)"], "the bonded HID peer is listed twice")
        sec.peers.clear()
        scope.tick()
        click(button(card, "Forget"))
        click(button(question(scope), "Forget"))
        expect(key not in link.devices and rows(card) == [], "the remembered keyboard stayed after Forget")
        expect(not radio.unpaired and not sec.forgot, "Forget tried removing a bond that didn't exist")
    finally:
        scope.root.delete()
        bthid.unregister(reg)


def role_card(reg, page_title, card_title):
    """Build the role card and record where its button opens Connections."""
    scope = Scope()
    asked = []
    panel = picker.Picker(reg, poll_ms=0)

    def open_picker(kind=None, only=None, device=None):
        asked.append((kind, only, device))
        panel.open(kind, only, device)

    scope.launcher = _Module()
    scope.launcher.shell = _Module()
    scope.launcher.shell.open_picker = open_picker
    col = lv.obj(scope.root)
    for card in pages.cards(page_title):
        made = card(scope, col)
        if card_title in texts(made):
            return made, asked, panel
    return None, asked, panel


@check
def each_page_lists_its_own_way_to_be_a_device():
    board(classic=[], le=[])
    reg = offers("usb", "bt", "ble")
    usb, usb_asked, usb_picker = role_card(reg, "USB", "What this board is to a computer")
    bt, bt_asked, bt_picker = role_card(reg, "Bluetooth", "What this board is to a phone or computer")
    for card, asked, panel, id, title in ((usb, usb_asked, usb_picker, "usb:local", "USB port"),
                                         (bt, bt_asked, bt_picker, "bt:local", "This board")):
        buttons = walk(card, lv.button_class)
        click(buttons[0])
        expect(asked == [(None, None, id)], "%s opens %r" % (title, asked))
        expect(len(buttons) == 1 and panel.heading.get_text() == title, "%s opens its device page" % title)
        click(panel.back)
        expect(not panel.is_open(), "Back returns to Settings from %s" % title)

    kind = "keys.out"
    label = picker.title(kind)
    usb_keys, bt_keys, ble_keys = (device.provider_name(t, kind) for t in ("usb", "bt", "ble"))
    reg.select(kind, usb_keys + ":0")
    expect("%s: %s" % (label, usb_keys) in texts(usb), "USB shows the chosen keyboard")
    expect("%s: Nothing chosen" % label in texts(bt), "Bluetooth excludes the USB keyboard")
    reg.select(kind, [bt_keys + ":0", ble_keys + ":0"])
    expect("%s: 2 chosen" % label in texts(bt), "Bluetooth counts both of its chosen keyboards")
    expect("%s: Nothing chosen" % label in texts(usb), "USB excludes the Bluetooth keyboards")
    reg.pin(kind, [bt_keys + ":0"], "Example app")
    expect("%s: %s (pinned by Example app)" % (label, bt_keys) in texts(bt),
           "Bluetooth shows the pinned keyboard and its owner")
    usb.delete()
    bt.delete()
    reg.unpin(kind, "Example app")
    reg.select(kind, None)


@check
def role_cards_hide_without_their_providers():
    board(classic=None)
    reg = offers()
    bt, _, _ = role_card(reg, "Bluetooth", "What this board is to a phone or computer")
    expect(bt is None, "a desktop without Bluetooth HID shows the Bluetooth role card")
    reg = offers("ble")
    usb, _, _ = role_card(reg, "USB", "What this board is to a computer")
    expect(usb is None, "a board with only Bluetooth HID shows the USB role card")
    reg = offers("usb")
    bt, _, _ = role_card(reg, "Bluetooth", "What this board is to a phone or computer")
    expect(bt is None, "a board with only USB HID shows the Bluetooth role card")


@check
def settings_opens_bluetooth_pairing_directly():
    class Keyboard(endpointkit.Provider):
        pairs = True
        transport = "ble"
        role = endpointkit.USE

        def discover(self, on):
            looking.append(on)
            if on and fail:
                raise OSError()

    looking = []
    fail = False
    reg = offers()
    reg.register(Keyboard("keys", "ble-keys"))
    panel = picker.Picker(reg, poll_ms=0)
    scope = Scope()
    scope.launcher = _Module()
    scope.launcher.shell = _Module()

    def open_picker():
        panel.open()
        return panel

    scope.launcher.shell.open_picker = open_picker
    col = lv.obj(scope.root)
    for card in pages.cards("Bluetooth"):
        card(scope, col)
    pair = button(col, "Pair new device")
    expect(pair is not None, "Settings > Bluetooth needs a pairing button")
    click(pair)
    expect(panel.said.startswith("Searching...") and looking == [True], "the tap starts discovery")
    click(panel.back)
    expect(not panel.is_open() and looking == [True, False], "Back stops discovery and returns to Settings")
    fail = True
    click(pair)
    expect(panel._pair_error == "Can't start searching: OSError", "pairing stored %r" % (panel._pair_error,))
    panel.close()
    col.delete()


# -- plants ----------------------------------------------------------------------


def _plant_forget_all():
    # Forget hands unpair() nothing, which forgets every device.
    page.forget = lambda stack, key: page._classic().unpair()
    page.PairedCard.answer = lambda self, stack, key: (self.dismiss(), page.forget(stack, key), self.fill())


def _plant_no_ask():
    # Forget forgets at the tap.
    page.PairedCard.ask = lambda self, stack, key, title: self.answer(stack, key)


def _plant_stale():
    # The list is what was paired when the page opened.
    page.PairedCard.look = lambda self, t=None: None


def _plant_by_address():
    # Every device by its address, the phone playing included.
    page._names = lambda: {}


def _plant_every_transport():
    # The summary counts providers on other transports too.
    real = picker.summary
    picker.summary = lambda registry, kind, only=None: real(registry, kind)


def _plant_unguarded_radio():
    # The paired list asks a radio that's off and lets its error out.
    page.paired = lambda: [(page.CLASSIC, bytes(a), page.address(a)) for a in page._classic().paired()]


def _plant_any_error_is_off():
    # Any OSError from the radio reads as nothing paired.
    def paired():
        try:
            return [(page.CLASSIC, bytes(a), page.address(a)) for a in page._classic().paired()]
        except OSError:
            return []

    page.paired = paired


def _plant_half_drawn_stays():
    # A failed card's children stay on the page.
    real = settings._unavailable
    settings._unavailable = lambda body, error, drawn: real(body, error, body.get_child_count())


def _plant_one_card_blanks_the_page():
    # A card's error stops the page.
    settings._unavailable = lambda body, error, drawn: (_ for _ in ()).throw(error)


PLANTS = {
    "any-error-is-off": (_plant_any_error_is_off, "an_error_that_is_not_the_radio_being_off_shows_unavailable"),
    "half-drawn": (_plant_half_drawn_stays, "one_card_failing_leaves_the_rest_of_the_page"),
    "unguarded-radio": (_plant_unguarded_radio, "a_radio_that_is_off_has_nothing_paired"),
    "blank-page": (_plant_one_card_blanks_the_page, "one_card_failing_leaves_the_rest_of_the_page"),
    "every-transport": (_plant_every_transport, "each_page_lists_its_own_way_to_be_a_device"),
    "forget-all": (_plant_forget_all, "forget_forgets_that_one_only"),
    "no-ask": (_plant_no_ask, "forget_asks_first_and_cancel_keeps_it"),
    "stale": (_plant_stale, "a_device_paired_elsewhere_shows_while_you_look"),
    "by-address": (_plant_by_address, "each_device_is_listed_the_speakers_phone_by_name"),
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
    print("%d checks, %d failed (%s)" % (total, failed, sys.implementation.name))
    return failed


def main(argv):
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
    return 1 if run(only) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
