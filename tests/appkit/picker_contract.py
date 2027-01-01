# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's picker on real LVGL with no window, over endpointkit's fakes.

endpointkit's ``fake.bench`` stands in for a board's transports: I2S and
Bluetooth audio, MIDI, Wi-Fi and the rest, some of them slow to find. The
picker is opened over a running screen and pressed with a pointer and turned
with a wheel, and each check reads what endpointkit was told and what the
screen shows.

    python tests/appkit/picker_contract.py
    micropython tests/appkit/picker_contract.py

endpointkit and, on CPython, icons come from the omnipython checkout `_harness`
finds (``OMNIPYTHON_LIB``, or one beside this repository); MicroPython needs a
build with ttfio and icons frozen in. ``PICKER_SCREEN`` sets
the display (``480x320`` unless set); ``PICKER_SHOTS=<folder>`` saves each
page as a raw RGB565 frame (a ``w h`` line, then the pixels).
``PICKER_PLANT=<name>`` breaks the picker one way from `PLANTS`, and the
checks must then fail. Exits 1 if a check fails, 2 if something it needs
isn't there.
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
sys.path[:0] = [_join(_ROOT, "lib"), _TESTS,
                _join(_OMNI, "packages", "endpointkit"), _LIB]
# On MicroPython icons comes frozen, so its font stays in flash and off the heap.
if sys.implementation.name != "micropython":
    sys.path.insert(3, _join(_OMNI, "packages", "icons"))

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
    from endpointkit import fake
except ImportError as e:
    print("can't run the picker checks:", e)
    sys.exit(2)

import _headless
from applibs.ui import devices as D, picker as P
from applibs.app import connections

# The fakes are this device: the Shell registers no real provider beside them.
connections.register = lambda registry=None: []

SW, SH = (int(n) for n in (os.getenv("PICKER_SCREEN") or "480x320").split("x"))
SHOTS = os.getenv("PICKER_SHOTS")
failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


# -- plants: each must make a check fail -------------------------------------


def _plant_many_moves():
    # A MANY kind treated like a ONE kind: tapping a second peer drops the first.
    real = P.toggle

    def toggle(registry, kind, endpoint_id, confirm=False):
        registry.select(kind, [endpoint_id], confirm=confirm)
        return registry.chosen(kind)

    P.toggle = toggle
    return real


def _plant_never_asks():
    # A conflict is confirmed without asking.
    def choose(self, endpoint_id, confirm=False):
        real(self, endpoint_id, True)

    P.Picker.choose = choose


def _plant_deaf():
    # News from the registry never redraws the page.
    P.Picker._changed = lambda self, event, kind: None


def _plant_keeps_listening():
    # Closing leaves the registry subscription behind.
    P.Picker.close = lambda self: self.root.add_flag(lv.obj.FLAG.HIDDEN)


def _plant_no_pin_note():
    real = P.summary
    P.summary = lambda registry, kind: real(registry, kind).split(" (pinned")[0]


def _plant_pairs_blind():
    # Tapping something that needs pairing chooses it unpaired.
    def choose(self, endpoint_id, confirm=False):
        try:
            P.toggle(self.registry, self.kind, endpoint_id, confirm=confirm)
        except endpointkit.Conflict as c:
            self._ask(c, endpoint_id)
            return
        self.show(self.kind)

    P.Picker.choose = choose


def _plant_no_address():
    # The picker ignores what an endpoint's caps say.
    real = P.rows

    def rows(registry, kind):
        return [(ep, chosen, P._STATES.get(ep.state, ep.state)) for ep, chosen, _ in real(registry, kind)]

    P.rows = rows


def _plant_secret_dropped():
    # The password typed never reaches the provider.
    real = P.Picker._pair
    P.Picker._pair = lambda self, endpoint_id, field: real(self, endpoint_id, None)


def _plant_grant_asks_first():
    # What the browser asks about gets the picker's own question first.
    real = P.Picker.choose

    def choose(self, endpoint_id, confirm=False):
        ep = self.registry.find(endpoint_id)
        if ep is not None and ep.caps.get("grant"):
            self._ask_pair(ep)
            return
        real(self, endpoint_id, confirm)

    P.Picker.choose = choose


def _plant_settings_listed():
    # The kinds Settings opens are listed among Connections' groups too.
    real = endpointkit.group
    P.endpointkit.group = lambda kind: endpointkit.OTHER_GROUP if real(kind) == endpointkit.SETTINGS else real(kind)


def _plant_midi_in_first():
    # The MIDI group keeps endpointkit's order, MIDI in first.
    P.GROUP_FIRST = {}


def _plant_empty_says_nothing():
    # An empty Connections says it's empty and stops there.
    P.IN_SETTINGS = P.NOTHING
    P.Picker.open_settings = lambda self: None


def _plant_back_to_groups():
    # Back from a kind skips its group's page.
    P.Picker.go_back = lambda self: self.show_group(None)


def _plant_opens_nothing():
    # Choosing a serial port only marks it chosen, as before.
    real = P.Picker.__init__

    def init(self, *args, **kwargs):
        kwargs.pop("opens", None)
        real(self, *args, **kwargs)

    P.Picker.__init__ = init


def _plant_opens_twice():
    # An app that already uses the serial port gets a second one opened over it.
    from applibs.app import scope as scopes

    scopes.following = lambda kind: False


def _plant_heading_under_buttons():
    # The heading centred over the whole bar, where the buttons cover it.
    real = P.Picker.__init__

    def init(self, *args, **kwargs):
        real(self, *args, **kwargs)
        self.heading.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        self.heading.set_width(lv.SIZE_CONTENT)
        self.heading.align(lv.ALIGN.CENTER, 0, 0)

    P.Picker.__init__ = init


def _plant_rows_clip():
    # A row's names as wide as their text, cut off at the row's edge.
    real = P.Picker._row

    def _row(self, *args):
        b = real(self, *args)
        words = b.get_child(1)
        for i in range(words.get_child_count()):
            words.get_child(i).set_width(lv.SIZE_CONTENT)
        return b

    P.Picker._row = _row


def _plant_only_ignored():
    # A page opened at some providers lists every provider's endpoints.
    real = P.rows
    P.rows = lambda registry, kind, only=None, enabled_only=False: real(registry, kind, enabled_only=enabled_only)


def _plant_fold_usb_audio():
    real = D._service_rows

    def service_rows(registry, device_id, endpoint_detail):
        rows = real(registry, device_id, endpoint_detail)
        if device_id == "usb:local":
            rows = [row for row in rows if row[0] not in ("Speaker", "Microphone", "Headset")]
            rows.append(("Audio", None, False, []))
        return rows

    D._service_rows = service_rows


def _plant_forget_startup():
    endpointkit.Registry.set_device_setting = lambda self, device_id, key, value: None


def _plant_no_reset_note():
    D._reset_note = lambda ep, on: None


def _plant_no_port_notes():
    D._port_notes = lambda registry, device_id: ([], False, False)


def _plant_hide_bt_hid():
    D._hid_choices = lambda registry: ()


def _plant_grant_leaves_kind():
    # A kind page hides a browser grant that has a device to pair.
    D._listed_with_kind = lambda ep, pairing: (
        ep.state != endpointkit.NEEDS_PAIRING or ep.device not in pairing)


def _plant_grant_unexplained():
    # The Pair list tags a grant with its transport, as any other device.
    D._pairing_detail = lambda registry, device: D._detail(device)


def _plant_pairs_into_nothing():
    # Pairing opens the paired device's page, even when it is no longer there.
    def pair_peer(self, device_id, field):
        secret = field.get_text() if field is not None else None
        self._dismiss()
        try:
            self.registry.pair_device(device_id, secret)
        except ValueError as error:
            ep = D._pairing_endpoint(self.registry, device_id)
            if ep is None:
                self._draw()
            else:
                self._ask_pair(ep, str(error), submit=lambda field: self._pair_peer(device_id, field))
        else:
            self.show_device(device_id)

    P.Picker._pair_peer = pair_peer


PLANTS = {
    "grant_leaves_kind": _plant_grant_leaves_kind,
    "grant_unexplained": _plant_grant_unexplained,
    "pairs_into_nothing": _plant_pairs_into_nothing,
    "fold_usb_audio": _plant_fold_usb_audio,
    "forget_startup": _plant_forget_startup,
    "hide_bt_hid": _plant_hide_bt_hid,
    "no_reset_note": _plant_no_reset_note,
    "no_port_notes": _plant_no_port_notes,
    "only_ignored": _plant_only_ignored,
    "heading_under_buttons": _plant_heading_under_buttons,
    "rows_clip": _plant_rows_clip,
    "opens_nothing": _plant_opens_nothing,
    "opens_twice": _plant_opens_twice,
    "settings_listed": _plant_settings_listed,
    "back_to_groups": _plant_back_to_groups,
    "midi_in_first": _plant_midi_in_first,
    "empty_says_nothing": _plant_empty_says_nothing,
    "grant_asks_first": _plant_grant_asks_first,
    "no_address": _plant_no_address,
    "pairs_blind": _plant_pairs_blind,
    "secret_dropped": _plant_secret_dropped,
    "many_moves": _plant_many_moves,
    "never_asks": _plant_never_asks,
    "deaf": _plant_deaf,
    "keeps_listening": _plant_keeps_listening,
    "no_pin_note": _plant_no_pin_note,
}

plant = os.getenv("PICKER_PLANT")
if plant:
    PLANTS[plant]()


# -- reading the screen ------------------------------------------------------


def rows(p):
    """``(button, text, detail, checked)`` for each row of the list on show."""
    out = []
    for i in range(p.list.get_child_count()):
        b = p.list.get_child(i)
        if b.get_child_count() < 2:
            continue   # a text row, not a button
        slot, words = b.get_child(0), b.get_child(1)
        text = words.get_child(0).get_text()
        detail = words.get_child(1).get_text() if words.get_child_count() > 1 else ""
        out.append((b, text, detail, slot.get_child_count() > 0))
    return out


def texts(p):
    return [r[1] for r in rows(p)]


def row(p, text):
    for r in rows(p):
        if r[1] == text:
            return r
    return None


def centre(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return (a.x1 + a.x2) // 2, (a.y1 + a.y2) // 2


def tap(obj):
    obj.scroll_to_view_recursive(False)   # as you'd scroll to it
    x, y = centre(obj)
    # Each half longer than LVGL's 30 ms input read, so neither is missed.
    _headless.touch(x, y, True, 50)
    _headless.touch(x, y, False, 50)


def settle(ms=1000):
    for _ in range(ms // 50):
        _headless.advance(50)


def fits(obj):
    """Whether *obj* is wholly on the screen."""
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1 >= 0 and a.y1 >= 0 and a.x2 < SW and a.y2 < SH


def shot(name):
    _headless.refresh()
    if SHOTS:
        _headless.save_raw(_join(SHOTS, name + ".raw"), SW, SH)


# -- the checks --------------------------------------------------------------

_headless.display(SW, SH)
_headless.pointer()
app = lv.obj(None)
lv.label(app).set_text("The running app")
lv.screen_load(app)
# The app has a wheel on its own group: the picker must take it while open.
app_group = lv.group_create()
app_buttons = [lv.button(app), lv.button(app)]
for b in app_buttons:
    app_group.add_obj(b)
wheel = _headless.wheel(app_group)

reg = endpointkit.Registry()
fakes = fake.bench(reg, delay=2)

# Without the screen: the kinds, in the picker's order, the strangers last by name.
order = P.kinds(reg)
check(order == ["audio.out", "audio.in", "midi.in", "midi.out", "net", "camera",
                "espnow.peer", "thread.net"], "the kinds in order: %r" % (order,))
check(P.title("audio.out") == "Audio out" and P.title("espnow.peer") == "ESP-NOW peers",
      "a kind's title is endpointkit's, an added kind's too")
endpointkit.add_kind("test.bare", endpointkit.MANY)
check(P.title("test.bare") == "test.bare" and P.icon("test.bare") == P.OTHER_ICON,
      "a kind added with no title is its name, with the other icon")
endpointkit.add_kind("test.odd", endpointkit.MANY, icon="no_such_icon")
check(P.icon("audio.out") == "volume_up" and P.icon("test.odd") == P.OTHER_ICON,
      "endpointkit's icon, or the other one when icons hasn't it")
check(P.summary(reg, "audio.out") == "Nothing chosen", "nothing chosen yet")
# The first page's groups, each with only its own kinds; the network is in Settings.
check(P.groups(reg) == ["Sound", "MIDI", "Screens", "Links"], "the groups in order: %r" % (P.groups(reg),))
check(P.kinds(reg, "Sound") == ["audio.out", "audio.in"] and P.kinds(reg, "Links") == ["espnow.peer", "thread.net"],
      "a group's kinds: %r, %r" % (P.kinds(reg, "Sound"), P.kinds(reg, "Links")))
check(P.group_icon("MIDI") == "piano" and P.group_icon("Nowhere") == P.OTHER_ICON, "each group's icon")
check(P.kinds(reg, "MIDI") == ["midi.out", "midi.in"],
      "MIDI out leads its group, though endpointkit lists MIDI in first: %r" % (P.kinds(reg, "MIDI"),))

p = P.Picker(reg)
check(not p.is_open(), "made hidden")
p.open()
_headless.advance(20)
check(p.is_open(), "open shows it")
check(p.heading.get_text() == "Connections", "the first page's heading")
names = texts(p)
check(names == ["Sound", "MIDI", "Screens", "Links"], "a row per group: %r" % (names,))
check(row(p, "Sound")[2] == "Audio out, Audio in", "a group's row names its kinds: %r" % (row(p, "Sound")[2],))
check(row(p, "MIDI")[2] == "MIDI out, MIDI in", "MIDI's row names out first: %r" % (row(p, "MIDI")[2],))
check(all(fits(r[0]) or r[0].get_y() > 0 for r in rows(p)), "rows stay on the screen's width")
shot("groups")
tap(row(p, "Screens")[0])
check(p.kind == "camera", "a group with one kind opens that kind")
tap(p.back)
check(p.kind is None and p.section is None, "and back from it goes to the groups")

# A kind's page: what's found at once, then the slow ones as they're found.
tap(row(p, "Sound")[0])
check(texts(p) == ["Audio out", "Audio in"], "Sound's kinds: %r" % (texts(p),))
shot("sound")
tap(row(p, "Audio out")[0])
check(p.kind == "audio.out" and p.heading.get_text() == "Audio out", "tapping a kind opens its page")
check(texts(p) == ["Headphone jack", "Add a device"], "the I2S jack is there at once: %r" % (texts(p),))
settle(1000)
found = texts(p)
check("Bluetooth speaker" in found and "Earbuds" in found,
      "the Bluetooth ones show up as they're found: %r" % (found,))
buds = row(p, "Earbuds")
check(buds is not None and buds[2] == "Needs pairing", "what needs pairing says so")

# audio.out takes many: tapping adds, tapping again drops, and starts and stops.
tap(row(p, "Headphone jack")[0])
check(reg.chosen("audio.out") == ["i2s:0"], "tapping chooses: %r" % (reg.chosen("audio.out"),))
check(fakes["i2s"].started == ["0"], "the chosen jack is started")
check(row(p, "Headphone jack")[3], "the chosen row has its tick")
tap(row(p, "Bluetooth speaker")[0])
check(reg.chosen("audio.out") == ["i2s:0", "a2dp:spk"],
      "a kind that takes many takes both: %r" % (reg.chosen("audio.out"),))
shot("audio_out")
tap(row(p, "Headphone jack")[0])
check(reg.chosen("audio.out") == ["a2dp:spk"], "and tapping one again drops it: %r" % (reg.chosen("audio.out"),))
check(fakes["i2s"].started == [], "the dropped jack is stopped")

# What's lost while the page is open goes from it.
fakes["a2dp"].remove("buds")
settle(500)
check(row(p, "Earbuds") is None, "an endpoint that goes leaves the page")

tap(p.back)
check(p.kind is None and p.heading.get_text() == "Sound", "back goes to the kind's group")
out = row(p, "Audio out") or (None, "", "", False)
check(out[2] == "Bluetooth speaker", "the kind's row says what's chosen: %r" % (out[2],))
if p.section is not None:
    tap(p.back)
check(row(p, "Sound")[2] == "Bluetooth speaker", "and so does its group's: %r" % (row(p, "Sound")[2],))

# The network takes one: tapping moves the choice. Settings opens it.
p.show("net")
settle(1000)
tap(row(p, "Ethernet")[0])
check(reg.chosen("net") == ["eth:0"], "a kind that takes one moves to the tap: %r" % (reg.chosen("net"),))
check(row(p, "Ethernet")[3] and not row(p, "Wi-Fi: home")[3], "the tick is on the one chosen")
check(row(p, "Wi-Fi: home")[2] == "Connected", "a connected endpoint says so")

# A network behind a password asks for it, on the keyboard, before it's chosen.
from applibs.app import keys


def type_in(text):
    for ch in text:
        keys.push(ch)
    settle(200)


tap(row(p, "Wi-Fi: cafe")[0])
check(p.asking is not None and p.typing is not None, "a network that needs its password asks for it")
check(reg.chosen("net") == ["eth:0"], "nothing is chosen while it asks")
if p.typing is not None:
    check(p.typing.get_password_mode(), "the password is hidden as it's typed")
    check(keys.is_shown() and keys.keyboard().get_textarea() == p.typing, "the on-screen keyboard opens on it")
    shot("join")
    type_in("latte")
    keys.push(lv.KEY.ENTER)
    settle(200)
check(p.asking is not None and reg.chosen("net") == ["eth:0"], "a wrong password is refused and asked again")
said = p.asking.get_content().get_child(0).get_text() if p.asking is not None else ""
check("Wrong password" in said, "saying why: %r" % (said,))
if p.typing is not None:
    type_in("espresso")
    tap(p.asking.get_footer().get_child(0))   # Join
check(p.asking is None and reg.chosen("net") == ["wlan:cafe"],
      "the right one joins and is chosen: %r" % (reg.chosen("net"),))
check(not keys.is_shown() and keys.keyboard().get_textarea() is None, "the keyboard closes with the question")
check(row(p, "Wi-Fi: cafe")[2] == "", "and it no longer needs joining: %r" % (row(p, "Wi-Fi: cafe")[2],))
if p.asking is not None:   # a broken join leaves it asking; the checks below need the page
    p._answer("wlan:cafe", False)
tap(row(p, "Ethernet")[0])

# A device that needs pairing and asks nothing typed: a yes pairs it, then a
# choice that would stop something sharing its radio asks first.
tap(row(p, "Phone over Bluetooth")[0])
check(p.asking is not None and p.typing is None, "pairing with nothing to type asks only a yes")
check(reg.chosen("net") == ["eth:0"], "and chooses nothing yet")
if p.asking is not None:
    tap(p.asking.get_footer().get_child(0))   # Pair
check(reg.find("btpan:phone").state == endpointkit.AVAILABLE, "Pair pairs it")
check(p.asking is not None, "a conflict asks before stopping anything")
check(reg.chosen("audio.out") == ["a2dp:spk"] and reg.chosen("net") == ["eth:0"],
      "nothing changes while it asks")
shot("conflict")
if p.asking is not None:
    tap(p.asking.get_footer().get_child(1))   # Cancel
    check(p.asking is None and reg.chosen("net") == ["eth:0"], "Cancel changes nothing")
tap(row(p, "Phone over Bluetooth")[0])
if p.asking is not None:
    tap(p.asking.get_footer().get_child(0))   # Stop it
check(reg.chosen("net") == ["btpan:phone"], "Stop it makes the choice: %r" % (reg.chosen("net"),))
check(reg.chosen("audio.out") == [], "and drops what shared the radio: %r" % (reg.chosen("audio.out"),))
check(row(p, "Phone over Bluetooth")[3] and not row(p, "Ethernet")[3], "the tick moved")

# Back from a kind in Settings closes the picker, back to the Settings page.
tap(p.back)
check(not p.is_open(), "back from the network closes the picker")
p.open()
check(p.kind is None and p.heading.get_text() == "Connections", "it opens again on the groups")

# A start that fails says why on its row.
tap(row(p, "MIDI")[0])
tap(row(p, "MIDI in")[0])
fakes["uart"].fail.append("1")
tap(row(p, "MIDI DIN in")[0])
detail = row(p, "MIDI DIN in")[2]
check("won't start" in detail, "a failed start shows its error: %r" % (detail,))

# Scan asks the providers again.
fakes["uart"].add("2", "MIDI DIN in 2")
fakes["uart"]._dirty = False   # only a scan finds it now
tap(p.scan)
check(row(p, "MIDI DIN in 2") is not None, "Scan finds what's new")

# What the browser asks about itself (a page's "Allow MIDI") pairs at the
# tap, with no question of the picker's, and what it grants is listed.
class _Grant(endpointkit.Provider):
    kind = "midi.out"
    name = "page"

    def __init__(self):
        endpointkit.Provider.__init__(self)
        self.asked = 0

    def scan(self):
        if self.asked:
            return [self.endpoint("synth", "Web synth")]
        return [self.endpoint("allow", "Allow MIDI", endpointkit.NEEDS_PAIRING, caps={"grant": True})]

    def pair(self, endpoint, secret=None):
        self.asked += 1


grant = reg.register(_Grant())
tap(p.back)
tap(row(p, "MIDI out")[0])
tap(row(p, "Allow MIDI")[0])
check(p.asking is None, "the browser's grant opens no question of the picker's")
check(grant.asked == 1, "one tap has the browser ask: %d" % grant.asked)
check(row(p, "Web synth") is not None, "what it grants is listed: %r" % (texts(p),))
if p.asking is not None:
    p._answer("page:allow", False)
reg.unregister(grant)


# A tap that looks (network MIDI sessions) says what it does in place of
# "Needs pairing", and a connected endpoint's detail (OSC's address) is shown.
class _Says(endpointkit.Provider):
    kind = "midi.in"
    name = "says"

    def scan(self):
        return [self.endpoint("allow", "Find network MIDI sessions", endpointkit.NEEDS_PAIRING,
                              caps={"grant": True, "why": "Tap to look on the network"}),
                self.endpoint("osc", "OSC on port 8000", endpointkit.CONNECTED,
                              caps={"detail": "Send to 10.0.0.5, port 8000"})]


says = reg.register(_Says())
said = [r[2] for r in P.rows(reg, "midi.in") if r[0].provider is says]
check(said == ["Tap to look on the network", "Send to 10.0.0.5, port 8000"],
      "a tap that looks says so, and a connected endpoint its detail: %r" % (said,))
reg.unregister(says)

# A pin is shown, and the device's choice under it is kept.
reg.pin("net", ["eth:0"], "Synth Station")
summary = P.summary(reg, "net")
check("pinned by Synth Station" in summary, "the kind's summary names the pin: %r" % (summary,))
p.show("net")
check(not p.note.has_flag(lv.obj.FLAG.HIDDEN) and "Synth Station" in p.note.get_text(),
      "the kind's page says the app is using its own choice")
check(row(p, "Phone over Bluetooth")[3], "the device's own choice keeps its tick under the pin")
shot("pinned")
reg.unpin("net", "Synth Station")

# An encoder works it: turn to a row, press to choose.
p.show("audio.out")
target = row(p, "Headphone jack")[0]
for _ in range(p.group.get_obj_count()):
    if p.group.get_focused() == target:
        break
    _headless.turn(1)
_headless._wheel["pressed"] = True
_headless.advance(50)
_headless._wheel["pressed"] = False
_headless.advance(50)
if p.asking is not None:
    p.choose("i2s:0", confirm=True)
check(reg.chosen("audio.out") == ["i2s:0"], "a wheel turns to a row and chooses it: %r" % (reg.chosen("audio.out"),))

# The Unix CircuitPython build has no socket module for castdisplay.
if sys.implementation.name != "circuitpython":
    from castdisplay.endpoints import Mirror

    class _MirrorPanel:
        def framebuffers(self):
            return (bytearray(2), None, None, 2)

    fresh = endpointkit.Registry(store=None)
    fresh.register(Mirror(display=_MirrorPanel(), password="test"))
    cast_picker = P.Picker(fresh, poll_ms=0)
    cast_picker.open("cast.target")
    check(row(cast_picker, "Mirror to a browser") is not None,
          "fresh Cast to lists Mirror to a browser")
    cast_picker.open()
    check(row(cast_picker, "Mirror to a browser") is None,
          "the board's browser mirror has no Devices row")
    cast_picker.close()

# A mirror says why it can't run, and where to open it once it does.
import _mirror_standin  # noqa: E402

mirror = reg.register(_mirror_standin.Mirror(password=None))
p.show("cast.target")
detail = row(p, "Browser on this network")[2]
check("WebREPL password" in detail, "an unavailable mirror says why: %r" % (detail,))
mirror.password = "secret"
reg.poll()
p.show("cast.target")
tap(row(p, "Browser on this network")[0])
reg.poll()
p.show("cast.target")
detail = row(p, "Browser on this network")[2]
check(detail == "Open http://192.0.2.7/", "a chosen mirror says where to open it: %r" % (detail,))
mirror.watch()
reg.poll()
p.show("cast.target")
detail = row(p, "Browser on this network")[2]
check(detail.endswith("someone is viewing"), "and whether someone is: %r" % (detail,))
tap(row(p, "Browser on this network")[0])   # tapping the chosen one keeps it
check(reg.chosen("cast.target") == ["mirror:browser"], "tapping it again keeps it on")
reg.select("cast.target", None)
reg.poll()
p.show("cast.target")
detail = row(p, "Browser on this network")[2]
check("http" not in detail, "let go, the address goes: %r" % (detail,))

# Every kind outside Settings is a tap or two away, and only those.
p.show_group(None)
names = texts(p)
reached = []
for g in names:
    tap(row(p, g)[0])
    if p.kind is not None:
        reached.append(p.kind)   # a group with one kind opens it
    else:
        check(p.heading.get_text() == g, "a group's page has its name: %r" % (p.heading.get_text(),))
        for t in texts(p):
            tap(row(p, t)[0])
            reached.append(p.kind)
            tap(p.back)
    tap(p.back)
    if p.section is not None:
        tap(p.back)
check(reached == [k for g in P.groups(reg) for k in P.kinds(reg, g)],
      "every kind outside Settings is reached from its group: %r" % (reached,))
check("net" not in reached, "the network isn't in Connections")
check(p.kind is None and p.section is None, "back from a group goes to the groups")

# Opened at some of a kind's providers, it lists only
# theirs, and the summary counts only what they found.
class _BoardAs(endpointkit.Provider):
    kind = "keys.out"

    def scan(self):
        return [self.endpoint("0", self.label)]


from endpointkit import device  # noqa: E402

device.add("keys.out")
for name, label in (("usb-device-keys-out", "Connected USB host"), ("ble-device-keys-out", "Phone over Bluetooth LE")):
    made = _BoardAs(name=name)
    made.label = label
    reg.register(made)
reg.refresh("keys.out")
reg.select("keys.out", ["ble-device-keys-out:0"])
usb_only = ("usb-device-keys-out",)
p.open("keys.out", only=usb_only)
check(texts(p) == ["Connected USB host"], "a page opened at USB lists only USB: %r" % (texts(p),))
check(P.summary(reg, "keys.out", usb_only) == "Nothing chosen",
      "and its summary leaves out the Bluetooth choice: %r" % (P.summary(reg, "keys.out", usb_only),))
tap(row(p, "Connected USB host")[0])
check(sorted(reg.chosen("keys.out")) == ["ble-device-keys-out:0", "usb-device-keys-out:0"],
      "choosing there keeps the other's choice: %r" % (reg.chosen("keys.out"),))
p.open("keys.out")
check(len(texts(p)) == 2, "opened without it, every provider's: %r" % (texts(p),))
reg.select("keys.out", None)
for made in reg.providers("keys.out"):
    reg.unregister(made)
p.open()

# Closing hides it and stops listening; the choices stay.
p.close()
check(not p.is_open(), "close hides it")
was = app_group.get_focused()
_headless.turn(1)
check(app_group.get_focused() != was, "the app has its wheel back")
p._dirty = False
fakes["i2s"].add("1", "Line out")
reg.poll()
check(not p._dirty, "a closed picker isn't told of news")
check(reg.chosen("audio.out") == ["i2s:0"], "the choice outlives the picker")



# An empty Connections: with nothing outside Settings, it says where the rest
# is set and opens Settings; without Settings to open, it only says it's empty.
bare = endpointkit.Registry()
asked = []
p = P.Picker(bare, settings=lambda: asked.append("settings"))
p.open()
_headless.advance(20)
check(p.said == P.IN_SETTINGS, "an empty Connections says what's set in Settings: %r" % (p.said,))
check(texts(p) == ["Settings"], "with a button to Settings: %r" % (texts(p),))
shot("empty")
if row(p, "Settings") is not None:
    tap(row(p, "Settings")[0])
check(asked == ["settings"] and not p.is_open(), "the button closes the picker and opens Settings")
p = P.Picker(bare)
p.open()
_headless.advance(20)
check(p.said == P.NOTHING and texts(p) == [], "with no Settings to open, it only says it's empty")
p.close()

# The device's Connections shows why the USB host is waiting and clears the
# message on the next poll once the port is free.
status = ["A USB host is using this port."]
usb_host_status = P.connections.usb_host_status
P.connections.usb_host_status = lambda kind=None: status[0] if kind in (None, "keys") else ""
p = P.Picker()
p.open()
check(not p.note.has_flag(lv.obj.FLAG.HIDDEN) and p.note.get_text() == status[0],
      "Connections shows why the USB host is off")
p.show("keys")
check(not p.note.has_flag(lv.obj.FLAG.HIDDEN) and p.note.get_text() == status[0],
      "a page a USB device could fill says the same, as Settings opens it")
p.show("assistant")
check(p.note.has_flag(lv.obj.FLAG.HIDDEN), "a page it couldn't fill says nothing about USB")
p.show("keys")
status[0] = ""
p.tick()
check(p.note.has_flag(lv.obj.FLAG.HIDDEN), "Connections clears the USB host note when the port is free")
p.close()
P.connections.usb_host_status = usb_host_status

# The Shell opens one over the running app.
from applibs.app.shell import Shell


class _Launcher:
    home = None

    def __init__(self, names=()):
        self.asked = []
        self.names = names

    def request(self, name):
        self.asked.append(name)


s = Shell(_Launcher())
got = s.open_picker("net")
check(got is s.picker and got.kind == "net" and got.is_open(), "Shell.open_picker opens it at a kind")
got.close()
check(s.open_picker() is got, "and reuses it the next time")
got.close()
check(got._settings is None, "a device without Settings gets no button to it")
la = _Launcher(("home", "settings"))
s = Shell(la)
got = s.open_picker()
check(got._settings is not None, "the Shell gives the picker a way to Settings where there is one")
got.open_settings()
check(la.asked == ["settings"] and not got.is_open(), "which asks the launcher for Settings")

# Choosing a serial port opens Terminal on it, and the picker closes so it's in
# view, unless an open app uses the serial ports already. Letting one go, or
# choosing what no app shows, opens nothing.
from applibs.app import scope as scopes

if "serial" not in endpointkit.kinds():
    endpointkit.add_kind("serial", endpointkit.MANY, "Serial ports")


class Ports(endpointkit.Provider):
    kind = "serial"
    name = "uart"

    def scan(self):
        return [self.endpoint("gps_uart", "GPS UART"), self.endpoint("rs485", "RS485")]


sreg = endpointkit.Registry()
sreg.register(Ports())
la = _Launcher(("home", "terminal"))
s = Shell(la)
p = P.Picker(sreg, opens=s.open_for)
p.open("serial")
tap(row(p, "GPS UART")[0])
check(sreg.chosen("serial") == ["uart:gps_uart"], "the tap chose the port: %r" % (sreg.chosen("serial"),))
check(la.asked == ["terminal"], "choosing a serial port opens Terminal: %r" % (la.asked,))
check(not p.is_open(), "and the picker closes, so Terminal is in view")
p.open("serial")
tap(row(p, "GPS UART")[0])
check(sreg.chosen("serial") == [] and la.asked == ["terminal"] and p.is_open(), "letting it go opens nothing")


class Following:
    _follows = [("serial", None, None)]


follower = Following()
scopes._open.append(follower)
check(scopes.following("serial") and not scopes.following("audio.out"), "scope.following says which kinds an open app follows")
tap(row(p, "RS485")[0])
check(la.asked == ["terminal"] and p.is_open(), "with Terminal already following the serial ports, a choice opens no second one")
scopes._open.remove(follower)
p.close()
check(s.open_for("audio.out", reg.find("i2s:0")) is False and la.asked == ["terminal"], "a kind no app shows opens nothing")
check(Shell(_Launcher(("home",))).open_for("serial", sreg.find("uart:rs485")) is False,
      "a device without Terminal opens nothing")

# On a screen 240 pixels wide, a kind's heading sits clear of the bar's
# buttons and a long name wraps inside its row, so each is read whole.


def area(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a


def overlaps(a, b):
    return a.x1 <= b.x2 and b.x1 <= a.x2 and a.y1 <= b.y2 and b.y1 <= a.y2


def inside(a, b):
    return a.x1 >= b.x1 and a.x2 <= b.x2 and a.y1 >= b.y1 and a.y2 <= b.y2


class Cameras(endpointkit.Provider):
    kind = "camera"
    name = "medialink"

    def scan(self):
        return [self.endpoint("bm", "baby-monitor (camera over Wi-Fi)"),
                self.endpoint("door", "front-door-camera (camera over Wi-Fi)")]


class LongPorts(endpointkit.Provider):
    kind = "serial"
    name = "usbserial"

    def scan(self):
        return [self.endpoint("a", "USB serial adapter (CP2102N, 115200 baud)")]


nreg = endpointkit.Registry()
nreg.register(Cameras())
nreg.register(LongPorts())
nreg.poll()
narrow = lv.obj(lv.screen_active())
narrow.set_size(240, 240)
narrow.set_style_pad_all(0, 0)
narrow.set_style_border_width(0, 0)
p = P.Picker(nreg, parent=narrow)
for kind in ("camera", "serial"):
    p.open(kind)
    _headless.advance(20)
    head = area(p.heading)
    check(not any(overlaps(head, area(b)) for b in (p.back, p.scan, p.close_button)),
          "%s's heading is clear of the bar's buttons at 240 wide" % P.title(kind))
    found = rows(p)
    check(len(found) > 0, "%s's page lists its long names" % P.title(kind))
    for b, text, detail, _ in found:
        box = area(b)
        words = b.get_child(1)
        for i in range(words.get_child_count()):
            label = words.get_child(i)
            check(inside(area(label), box), "%r stays inside its row at 240 wide" % label.get_text())
    shot("narrow_" + kind.replace(".", "_"))
p.close()
narrow.delete()


# Two providers share a USB port. Its single Audio row works in both roles,
# while another audio kind page still has a way back to Devices.
class _Usb(endpointkit.Provider):
    transport = "usb"

    def scan(self):
        return [self.endpoint("0", self.name, device="usb:0",
                              caps={"device_name": "USB port"})]

    def apply(self, endpoint, chosen):
        applied.append((self.kind, chosen))


applied = []
links = endpointkit.Registry()
# Start with both roles unticked so only the picker changes them.
links.set_auto("audio.out", False)
links.set_auto("audio.in", False)
use = _Usb("audio.out", "usb-audio")
use.role = endpointkit.USE
offer = _Usb("audio.in", "usb-soundcard")
offer.role = endpointkit.OFFER
links.register(use)
links.register(offer)
device_picker = P.Picker(links, poll_ms=0)
device_picker.open("audio.out")
check(row(device_picker, use.name) is None, "an unticked device is absent from its kind")
add = row(device_picker, "Add a device")
check(add is not None, "the kind page links back to Devices")
if add is not None:
    tap(add[0])
    check(texts(device_picker).count("USB port") == 1, "one row for the USB port")
    tap(row(device_picker, "USB port")[0])
    check(device_picker.heading.get_text() == "USB port", "the device row opens its page")
    audio = device_picker.list.get_child(2)
    check(audio.get_child(0).get_text() == "Audio", "Audio has one short label for both roles")
    tap(audio.get_child(1))
    tap(device_picker.list.get_child(2).get_child(2))
    check(use.name + ":0" in links.enabled("audio.out") and
          offer.name + ":0" in links.enabled("audio.in"),
          "both Audio roles can be ticked")
    check(applied == [], "USB choices wait until you leave the page")
    tap(device_picker.back)
    check(device_picker.is_open() and row(device_picker, "USB port") is not None,
          "Back from a device in the list returns to Connections")
    check(sorted(applied) == [("audio.in", True), ("audio.out", True)],
          "leaving the USB page applies the ticks")
    device_picker.open("audio.out")
    check(row(device_picker, use.name) is not None, "a ticked device appears in its kind")
    links.unregister(use)
    links.unregister(offer)
    device_picker.open()
    saved = row(device_picker, "USB port")
    check(saved is not None, "an absent saved device is still listed")
    if saved is not None:
        check(saved[0].get_style_opa(0) == lv.OPA._60, "an absent saved device is dimmed")
        tap(saved[0])
        check(device_picker.heading.get_text() == "USB port", "an absent saved device still opens")
device_picker.close()

# Each of these devices has only one service, so a missing row leaves no tick.
for kind, label in (("camera", "Camera"), ("serial", "Serial")):
    single = endpointkit.Registry()
    provider = _Usb(kind, "usb-" + kind)
    provider.role = endpointkit.USE
    single.register(provider)
    single.poll()
    device_picker = P.Picker(single, poll_ms=0)
    device_picker.open(device="usb:0")
    service = device_picker.list.get_child(2)
    tick = service.get_child(1) if service is not None else None
    check(tick is not None and service.get_child(0).get_text() == label,
          "%s-only device shows its Use tick" % label)
    if tick is not None:
        tap(tick)
        check(single.enabled(kind) == [provider.name + ":0"], "the %s tick enables it" % label)
        check(device_picker.list.get_child(2).get_child(1).has_state(lv.STATE.CHECKED),
              "the %s tick stays checked after redraw" % label)
    device_picker.close()

def _offer_box(picker, name):
    for i in range(picker.list.get_child_count()):
        line = picker.list.get_child(i)
        if line.get_child_count() == 3 and line.get_child(0).get_text().split("\n", 1)[0] == name:
            return line.get_child(2)


def _startup_box(picker):
    for i in range(picker.list.get_child_count()):
        item = picker.list.get_child(i)
        if isinstance(item, lv.checkbox) and item.get_text() == "Keep on at start":
            return item


class _SoundCard(_Usb):
    role = endpointkit.OFFER

    def scan(self):
        modes = [self.endpoint(local_id, label, device="usb:local", caps={"device_name": "USB port"})
                 for local_id, label in (("speaker", "Speaker"), ("mic", "Microphone"), ("headset", "Headset"))]
        return modes + [self.endpoint("off", "Off")]


def _check_usb_audio():
    endpointkit.device.add("soundcard.out")
    links = endpointkit.Registry()
    snapshots = []
    links.set_store({}, on_save=snapshots.append)
    sound = links.register(_SoundCard("soundcard.out", "usb-device-soundcard-out"))
    device_picker = P.Picker(links, poll_ms=0)
    device_picker.open(device="usb:local")
    for mode, name in (("mic", "Microphone"), ("headset", "Headset"), ("speaker", "Speaker")):
        box = _offer_box(device_picker, name)
        check(box is not None, "USB %s has its own Be tick" % name)
        if box is not None:
            tap(box)
            check(links.chosen(sound.kind) == [sound.name + ":" + mode], "the USB %s tick selects its own mode" % name)
            check(_offer_box(device_picker, name).has_state(lv.STATE.CHECKED), "USB %s stays checked" % name)
            tap(_offer_box(device_picker, name))
            check(links.chosen(sound.kind) == [sound.name + ":off"], "the USB %s tick chooses Off" % name)
    speaker = _offer_box(device_picker, "Speaker")
    headset = _offer_box(device_picker, "Headset")
    if speaker is not None and headset is not None:
        tap(speaker)
        tap(_offer_box(device_picker, "Headset"))
        check(links.chosen(sound.kind) == [sound.name + ":headset"] and
              not _offer_box(device_picker, "Speaker").has_state(lv.STATE.CHECKED),
              "switching USB audio modes leaves only the new mode checked")
    box = _startup_box(device_picker)
    check(box is not None and not box.has_state(lv.STATE.CHECKED), "USB startup is off by default")
    if box is not None:
        tap(box)
    device_picker.close()
    restored = endpointkit.Registry()
    if snapshots:
        restored.set_store(snapshots[-1])
    check(restored.device_setting("usb:local", "keep_on_start") is True, "the USB startup switch survives in device settings")
    restored.register(_SoundCard(sound.kind, sound.name))
    device_picker = P.Picker(restored, poll_ms=0)
    device_picker.open(device="usb:local")
    box = _startup_box(device_picker)
    check(box is not None and box.has_state(lv.STATE.CHECKED), "the USB page shows the saved startup switch")
    if box is not None:
        tap(box)
    check(restored.device_setting("usb:local", "keep_on_start") is False, "USB startup can be turned off again")
    device_picker.close()


_check_usb_audio()


class _Webcam(_Usb):
    role = endpointkit.OFFER
    state = endpointkit.AVAILABLE
    scans = 0
    fail = False

    def scan(self):
        self.scans += 1
        camera = self.endpoint("0", "Connected USB host", self.state,
                               {"device_name": "USB port"}, device="usb:local")
        return [camera, self.endpoint("off", "Off")]

    def apply(self, endpoint, chosen):
        if self.fail and chosen and endpoint.local_id == "0":
            raise OSError("Webcam couldn't start")
        super().apply(endpoint, chosen)


endpointkit.device.add("camera.out")
links = endpointkit.Registry()
webcam = links.register(_Webcam("camera.out", "usb-device-camera-out"))
camera_id, off_id = webcam.name + ":0", webcam.name + ":off"
links.select(webcam.kind, off_id)
webcam_shell = Shell(_Launcher(("settings",)))
webcam_shell.picker = P.Picker(links, poll_ms=0)
device_picker = webcam_shell.open_picker(device="usb:local")
tap(_offer_box(device_picker, "Camera"))
check(links.chosen(webcam.kind) == [camera_id], "ticking Camera replaces the old Off choice")
tap(_offer_box(device_picker, "Camera"))
check(links.chosen(webcam.kind) == [off_id], "unticking Camera restores the old Off choice")
check(camera_id not in links.enabled(webcam.kind), "unticking Camera disables the endpoint")
links.enable("usb:local", "Camera", endpointkit.OFFER)
device_picker.open(device="usb:local")
check(not _offer_box(device_picker, "Camera").has_state(lv.STATE.CHECKED),
      "a Camera endpoint ticked by older code still shows as off when Off is selected")
links.select(webcam.kind, None)
device_picker.open(device="usb:local")
tap(_offer_box(device_picker, "Camera"))
check(links.chosen(webcam.kind) == [camera_id], "ticking Camera also works with no previous choice")

scans = webcam.scans
webcam.state = endpointkit.CONNECTED
check(not device_picker.scan.has_flag(lv.obj.FLAG.HIDDEN), "the device page shows Refresh")
tap(device_picker.scan)
check(webcam.scans == scans + 1 and device_picker.heading.get_text() == "USB port",
      "Refresh scans again and stays on the device page")
box = _offer_box(device_picker, "Camera")
check(box is not None and box.get_parent().get_child(0).get_text() == "Camera\nConnected",
      "the Camera row says when its endpoint is connected")
tap(device_picker.back)
check(not device_picker.is_open(), "Back closes a device page opened directly")
device_picker.close()

links.select(webcam.kind, off_id)
webcam.fail = True
links.select(webcam.kind, camera_id)
device_picker.open(device="usb:local")
box = _offer_box(device_picker, "Camera")
check(box is not None and box.get_parent().get_child(0).get_text() ==
      "Camera\nConnected: Webcam couldn't start", "the Camera row shows the endpoint error")
device_picker.close()


class _UsbStorage(_Usb):
    role = endpointkit.OFFER

    def scan(self):
        modes = [self.endpoint(mode, label, caps={"device_name": "USB port"}, device="usb:local")
                 for mode, label in (("files", "Files"), ("drive", "SD card"))]
        return modes + [self.endpoint("off", "Not shared")]


endpointkit.device.add("storage.out")
links = endpointkit.Registry()
storage = links.register(_UsbStorage("storage.out", "usb-device-storage-out"))
links.select(storage.kind, storage.name + ":off")
device_picker = P.Picker(links, poll_ms=0)
device_picker.open(device="usb:local")
tap(_offer_box(device_picker, "Storage"))
check(links.chosen(storage.kind) == [storage.name + ":files"] and
      _offer_box(device_picker, "Storage").has_state(lv.STATE.CHECKED),
      "the Storage tick enables both modes while selecting the first")
links.select(storage.kind, storage.name + ":drive")
tap(_offer_box(device_picker, "Storage"))
check(links.chosen(storage.kind) == [storage.name + ":off"],
      "unticking Storage restores Off from its second mode too")
device_picker.close()


class _CpUsb(_Usb):
    """A USB role CircuitPython applies at the next reset, like cpusb's."""
    role = endpointkit.OFFER
    running = False
    on = False
    why = None
    state = endpointkit.AVAILABLE

    def scan(self):
        caps = {"device_name": "USB port", "reset": self.running != self.on}
        if self.why:
            caps["why"] = self.why
        return [self.endpoint("0", "Keyboard", device="usb:local", caps=caps, state=self.state)]

    def apply(self, endpoint, chosen):
        self.on = chosen
        endpoint.caps["reset"] = self.running != chosen


def _text_lines(picker):
    """The one-label note lines of the list."""
    out = []
    for i in range(picker.list.get_child_count()):
        item = picker.list.get_child(i)
        if item.get_child_count() == 1 and isinstance(item.get_child(0), lv.label):
            out.append(item.get_child(0).get_text())
    return out


def _button(picker, text):
    for i in range(picker.list.get_child_count()):
        item = picker.list.get_child(i)
        if isinstance(item, lv.button) and item.get_child(0).get_text() == text:
            return item


resets = []
before = D._CIRCUITPYTHON, D._reset_now
D._CIRCUITPYTHON, D._reset_now = True, lambda: resets.append(True)
try:
    links = endpointkit.Registry()
    cp = links.register(_CpUsb("keys.out", "usb-device-keys-out"))
    device_picker = P.Picker(links, poll_ms=0)
    device_picker.open(device="usb:local")
    check(_button(device_picker, "Reset now") is None and _startup_box(device_picker) is None,
          "CircuitPython USB offers no Keep switch and no Reset now before a change")
    check("Applies at each start" in _text_lines(device_picker), "CircuitPython USB says it applies at each start")
    tap(_offer_box(device_picker, "Keyboard"))
    check(links.chosen("keys.out") == ["usb-device-keys-out:0"] and cp.on,
          "a CircuitPython USB tick applies at once, not on leaving the page")
    reset_button = _button(device_picker, "Reset now")
    check(reset_button is not None, "a changed role offers Reset now")
    check("USB changes after a reset." in _text_lines(device_picker), "a changed role says it needs a reset")
    check("On after reset" in device_picker.list.get_child(2).get_child(0).get_text(),
          "the changed row says it is on after the reset")
    if reset_button is not None:
        tap(reset_button)
    check(resets == [True], "Reset now resets the board")
    tap(_offer_box(device_picker, "Keyboard"))
    check(_button(device_picker, "Reset now") is None, "putting a role back removes Reset now")
    cp.why, cp.state = "The CIRCUITPY drive is writable from the computer. Eject it, then reset.", endpointkit.UNAVAILABLE
    links.refresh("keys.out")
    device_picker.open(device="usb:local")
    check(cp.why in _text_lines(device_picker) and _offer_box(device_picker, "Keyboard") is None,
          "a read-only drive shows its reason in place of the ticks")
    device_picker.close()
finally:
    D._CIRCUITPYTHON, D._reset_now = before


class _BluetoothHid(endpointkit.Provider):
    def scan(self):
        device = "ble-hid" if self.name.startswith("ble-") else None
        return [self.endpoint("0", "Paired device over Bluetooth", device=device)]


for transport in ("bt", "ble"):
    links = endpointkit.Registry()
    snapshots = []
    links.set_store({}, on_save=snapshots.append)
    for kind in ("keys.out", "pointer.out", "gamepad.out"):
        endpointkit.device.add(kind)
        resource = "bt.hid" if transport == "bt" else "ble.server"
        links.register(_BluetoothHid(kind, endpointkit.device.provider_name(transport, kind), (resource,)))
    device_picker = P.Picker(links, poll_ms=0)
    device_picker.open()
    board = row(device_picker, "This board")
    check(board is not None, "%s HID-only board appears in Devices" % transport)
    if board is not None:
        tap(board[0])
        check(device_picker.heading.get_text() == "This board", "the board row opens the HID controls")
    else:
        device_picker.open(device="bt:local")
    for kind, name in (("keys.out", "Keyboard"), ("pointer.out", "Mouse"), ("gamepad.out", "Gamepad")):
        box = _offer_box(device_picker, name)
        check(box is not None, "%s %s is reachable from This board" % (transport, name))
        if box is not None:
            tap(box)
            check(links.chosen(kind) == [endpointkit.device.provider_name(transport, kind) + ":0"],
                  "%s %s starts from its Be tick" % (transport, name))
            tap(_offer_box(device_picker, name))
            check(links.chosen(kind) == [], "%s %s stops from its Be tick" % (transport, name))
    if transport == "bt" and board is not None:
        tap(_offer_box(device_picker, "Keyboard"))
        tap(_offer_box(device_picker, "Mouse"))
        check(device_picker.asking is not None and links.chosen("keys.out") and not links.chosen("pointer.out"),
              "Classic HID asks before switching from keyboard to mouse")
        if device_picker.asking is not None:
            tap(device_picker.asking.get_footer().get_child(0))
        check(not links.chosen("keys.out") and links.chosen("pointer.out") == ["bt-device-pointer-out:0"],
              "accepting the Classic HID conflict starts the mouse")
    box = _startup_box(device_picker)
    check(box is not None and not box.has_state(lv.STATE.CHECKED), "%s startup is off by default" % transport)
    if box is not None:
        tap(box)
    device_picker.close()
    restored = endpointkit.Registry()
    if snapshots:
        restored.set_store(snapshots[-1])
    check(restored.device_setting("bt:local", "keep_on_start") is True,
          "%s startup switch survives in device settings" % transport)
    kind = "keys.out"
    restored.register(_BluetoothHid(kind, endpointkit.device.provider_name(transport, kind)))
    device_picker = P.Picker(restored, poll_ms=0)
    device_picker.open(device="bt:local")
    box = _startup_box(device_picker)
    check(box is not None and box.has_state(lv.STATE.CHECKED), "%s page shows the saved startup switch" % transport)
    if box is not None:
        tap(box)
    check(restored.device_setting("bt:local", "keep_on_start") is False, "%s startup can be turned off again" % transport)
    device_picker.close()

    if transport == "ble":
        before = D._CIRCUITPYTHON
        try:
            D._CIRCUITPYTHON = True
            device_picker.open(device="bt:local")
            check(_offer_box(device_picker, "Keyboard") is not None and _startup_box(device_picker) is None,
                  "CircuitPython still offers BLE roles while hiding the startup switch")
            device_picker.close()
        finally:
            D._CIRCUITPYTHON = before


class _PairingPeer(endpointkit.Provider):
    pairs = True
    role = endpointkit.USE

    def __init__(self, transport, label, asks=None):
        super().__init__("keys", transport + "-keys")
        self.transport = transport
        self.label = label
        self.asks = asks
        self.seen = self.paired = False
        self.discovery = []
        self.secrets = []

    def discover(self, on):
        self.discovery.append(on)
        self.seen = self.seen or on

    def scan(self):
        if self.seen or self.paired:
            state = endpointkit.AVAILABLE if self.paired else endpointkit.NEEDS_PAIRING
            return [self.endpoint("peer", self.label, state, asks=self.asks,
                                  device=self.transport + ":peer")]
        return []

    poll = scan

    def pair(self, endpoint, secret=None):
        if self.asks and secret != "1234":
            raise ValueError("Wrong PIN")
        self.secrets.append(secret)
        self.paired = True


def _check_pairing():
    registry = endpointkit.Registry()
    local = _PairingPeer("usb", "USB keyboard")
    local.pairs = False
    local.paired = True
    registry.register(local)
    picker = P.Picker(registry, poll_ms=0)
    picker.open()
    label = "Pair new device"
    check(label not in texts(picker), "providers without pairing do not show Pair new device")
    classic = registry.register(_PairingPeer("bt", "Classic keyboard", endpointkit.PIN))
    ble = registry.register(_PairingPeer("ble", "BLE keyboard"))
    picker.open()
    check(texts(picker).count(label) == 1, "pairing providers show one Pair new device button")
    if row(picker, label) is None:
        picker.close()
        return
    tap(row(picker, label)[0])
    check(picker.said == "Searching... Put your device in pairing mode.",
          "the pairing page says what it is doing and how to make a device appear")
    stop = row(picker, "Stop searching")
    check(stop is not None, "the pairing page offers Stop searching")
    if stop is not None:
        tap(stop[0])
        check(classic.discovery == ble.discovery == [True, False] and label in texts(picker),
              "Stop searching stops both scans and returns to Connections")
        classic.discovery.clear()
        ble.discovery.clear()
        tap(row(picker, label)[0])
    picker.tick()
    check(classic.discovery == ble.discovery == [True] and not local.discovery,
          "Pair new device starts discovery on both radios")
    check([(r[1], r[2]) for r in rows(picker) if r[1] != "Stop searching"] == [(classic.label, "BT"), (ble.label, "BLE")],
          "one pairing list shows only unpaired devices with BT and BLE tags")
    tap(picker.back)
    check(classic.discovery == ble.discovery == [True, False] and label in texts(picker),
          "Back stops both scans and returns to Devices")
    tap(row(picker, label)[0])
    picker.close()
    check(classic.discovery == ble.discovery == [True, False, True, False],
          "closing the picker stops both scans")
    picker.open("keys")
    check(texts(picker) == [local.label, "Add a device"],
          "the kind page keeps local choices and sends pairing to Devices")
    picker.open()
    tap(row(picker, label)[0])
    picker.tick()
    tap(row(picker, classic.label)[0])
    check(picker.typing is not None and picker.typing.get_placeholder_text() == "PIN",
          "a device that asks for a PIN uses the pairing question")
    if picker.typing is not None:
        type_in("99")
        tap(picker.asking.get_footer().get_child(0))
        check(picker.typing is not None and classic.discovery[-1] is True,
              "a refused PIN can be retried while discovery stays open")
        type_in("1234")
        tap(picker.asking.get_footer().get_child(0))
    check(classic.secrets == ["1234"] and classic.discovery[-1:] == ble.discovery[-1:] == [False],
          "pairing passes the PIN and stops both scans")
    checkbox = picker.list.get_child(2).get_child(1) if picker.heading.get_text() == classic.label else None
    check(checkbox is not None and isinstance(checkbox, lv.checkbox)
          and not checkbox.has_state(lv.STATE.CHECKED)
          and not registry.enabled("keys") and not registry.chosen("keys"),
          "pairing opens the device page with no service ticked")
    picker.go_back()
    if row(picker, label) is not None:
        tap(row(picker, label)[0])
        picker.tick()
        tap(row(picker, ble.label)[0])
        check(ble.secrets == [None] and picker.asking is None and picker.heading.get_text() == ble.label,
              "a device that asks for no secret pairs at the tap")
    picker.close()


def _check_audio_pairing():
    class Radio:
        running = False
        seen = False
        calls = []

        def active(self):
            return True

        def inquiring(self):
            return self.running

        def inquiry(self, ms):
            self.calls.append(ms)
            self.running = ms > 0

        def paired(self):
            return [b"\x00\x00\x00\x00\x00\x01"]

        def found(self):
            return [(addr, "", 0, 0) for addr in self.paired() + [b"\x00\x00\x00\x00\x00\x02"]] if self.seen else []

    class Speaker(endpointkit.Provider):
        transport = "bt"
        role = endpointkit.USE
        scans = 0

        def scan(self):
            self.scans += 1
            if self.scans > 1:
                radio.inquiry(10240)
            return self.poll()

        def poll(self):
            return [self.endpoint(local, label, device="bt:" + local) for local, label in
                    [("000000000001", "Paired headphones"), ("000000000002", "Desk speaker")]] if radio.seen else []

    radio = Radio()
    sys.modules["btclassic"] = type("BluetoothModule", (), {"Bluetooth": staticmethod(lambda: radio)})
    registry = endpointkit.Registry()
    registry.register(Speaker("audio.out", "bt-out"))
    picker = P.Picker(registry, poll_ms=0)
    picker.open()
    pair_button = row(picker, "Pair new device")
    check(pair_button is not None, "an audio-only board offers pairing")
    if pair_button is not None:
        tap(pair_button[0])
        check(radio.calls == [10240] and row(picker, "Desk speaker") is None, "the audio scan starts at the tap")
        radio.seen = True
        picker.tick()
        speaker = row(picker, "Desk speaker")
        check(speaker is not None and row(picker, "Paired headphones") is None,
              "the unpaired audio result appears as it is found")
        if speaker is not None:
            tap(speaker[0])
            check(radio.calls == [10240, 0] and registry.chosen("audio.out") == ["bt-out:000000000002"],
                  "tapping audio stops inquiry and connects the chosen speaker")
    picker.close()


class _Page(endpointkit.Provider):
    """A browser page's permission: a device to pair that is gone once allowed,
    or, with *again*, one that stays so each tap adds a device."""

    pairs = True
    role = endpointkit.USE

    def __init__(self, name, transport, kind, label, why, again=False):
        super().__init__(kind, name)
        self.transport = transport
        self.label = label
        self.why = why
        self.again = again
        self.given = []

    def scan(self):
        found = [self.endpoint("port%d" % i, "%s %d" % (self.label, i), device="%s:%s:port%d" % (
            self.transport, self.name, i)) for i in self.given]
        if self.again or not self.given:
            found.append(self.endpoint("ask", self.label, endpointkit.NEEDS_PAIRING, caps={
                "grant": True, "why": self.why}, device="%s:%s:ask" % (self.transport, self.name)))
        return found

    def pair(self, endpoint, secret=None):
        self.given.append(len(self.given) + 1)


class _Refused(endpointkit.Provider):
    # What a browser without the API gives: an unavailable grant with no device.
    transport = "serial"
    pairs = True
    role = endpointkit.USE

    def scan(self):
        return [self.endpoint("ask", "Choose a serial port", endpointkit.UNAVAILABLE, caps={"why": "No Web Serial here"})]


def _check_grants():
    registry = endpointkit.Registry()
    allow = registry.register(_Page("webmidi", "midi", "midi.out", "Allow MIDI", "Tap to have the browser ask"))
    choose = registry.register(_Page("webble", "ble", "midi.in", "Choose a Bluetooth MIDI device",
                                     "Tap to choose", again=True))
    registry.register(_Refused("serial", "serial.page"))
    picker = P.Picker(registry, poll_ms=0)
    picker.open()
    tap(row(picker, "Pair new device")[0])
    picker.tick()
    names = [(r[1], r[2]) for r in rows(picker)]
    check(("Allow MIDI", "Tap to have the browser ask") in names and
          ("Choose a Bluetooth MIDI device", "Tap to choose") in names,
          "the Pair list offers each grant with what a tap does: %r" % (names,))
    check(all(r[1] != "Choose a serial port" for r in rows(picker)),
          "a grant the browser can't give is not offered")
    tap(row(picker, "Allow MIDI")[0])
    check(picker.asking is None and allow.given == [1], "one tap on a grant has the browser ask: %r" % (allow.given,))
    check(picker.heading.get_text() == "Connections" and row(picker, "Allow MIDI 1") is not None,
          "after a grant the Devices list shows the new device: %r" % picker.heading.get_text())
    check(row(picker, "Allow MIDI") is None, "a grant that was given leaves the list")
    picker.show(None)
    tap(row(picker, "Pair new device")[0])
    picker.tick()
    check(row(picker, "Allow MIDI") is None and row(picker, "Choose a Bluetooth MIDI device") is not None,
          "the Pair list keeps a chooser and drops the grant")
    tap(row(picker, "Choose a Bluetooth MIDI device")[0])
    check(choose.given == [1] and picker.heading.get_text() == "Connections"
          and row(picker, "Choose a Bluetooth MIDI device 1") is not None,
          "after a chooser the Devices list shows the device it added: %r" % picker.heading.get_text())
    picker.close()
    # The kind page still has the one-tap path to the same grants.
    registry = endpointkit.Registry()
    page = registry.register(_Page("webmidi", "midi", "midi.out", "Allow MIDI", "Tap to have the browser ask"))
    picker = P.Picker(registry, poll_ms=0)
    picker.open("midi.out")
    check(row(picker, "Allow MIDI") is not None, "the kind page lists a grant that has a device: %r" % (texts(picker),))
    if row(picker, "Allow MIDI") is not None:
        tap(row(picker, "Allow MIDI")[0])
        check(page.given == [1] and picker.asking is None,
              "one tap on the kind page's grant has the browser ask, with no question of the picker's")
    picker.close()


_check_pairing()
_check_audio_pairing()
_check_grants()
print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
