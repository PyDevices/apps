# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that Bluetooth Receiver's screen fits every display size, in one interpreter.

    python btreceiver_layout.py   (from tests/)

The screen is built in the app areas applibs.app's status bar leaves on a
170 x 320, 320 x 170, 240 x 320, 320 x 240, 320 x 480, 480 x 320 and
800 x 480 display and on round 240 x 240 and 480 x 480 panels. In each,
while pairing, playing a track, ringing, on a call, and with the phone's
keypad, its texts, a text open and a new text's card, every widget that
shows has to lie inside the area, inside the circle on a round panel, and
clear of its Home button. Prints PASS or FAIL per size and state, then
ALL PASSED.
"""

import sys

sys.path.insert(0, "..")
sys.path.insert(0, "../lib")  # ahead of tests/, whose applibs.app folder would hide the real one

import lvgl as lv  # noqa: E402

import _headless  # noqa: E402

_headless.display(800, 800)

from apps.nowplaying import phone as phonemod  # noqa: E402
from apps.nowplaying import screen as screenmod  # noqa: E402

# The app area on each display: (width, height, round, calls setting in the app's area).
AREAS = (
    (800, 440, False, False),  # 800 x 480 under the status bar
    (800, 416, False, True),   # 800 x 480 under a 64-pixel header, the setting in the app's area
    (480, 288, False, True),   # 480 x 320 under the status bar
    (320, 418, False, True),   # 320 x 480 under the status bar and its status row
    (170, 290, False, True),   # 170 x 320 with room above the settings row for the cap
    (320, 170, False, True),   # 320 x 170 with the compact cap
    (240, 290, False, True),   # 240 x 320 with room above the settings row for the cap
    (320, 188, False, True),   # 320 x 240 under the status bar and its status row
    (240, 240, True, True),    # round, under the compact cap
    (480, 480, True, True),
)
SLACK = 1  # pixels a box may stray, for rounding

failures = []


def check(name, ok, why=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL %s: %s" % (name, why))
        failures.append(name)


class _Scope:
    header = None
    status = None

    def __init__(self, root, size=None):
        self.root = root
        self.size = size
        self.pending = None

    def after(self, ms, fn):
        self.pending = fn

    def run_pending(self):
        fn, self.pending = self.pending, None
        fn(None)


def shown(obj):
    return not obj.has_flag(lv.obj.FLAG.HIDDEN)


def boxes(obj, out, clip=None):
    """Every shown descendant of *obj*, with its screen coordinates: the
    part showing, inside a parent the app set to scroll."""
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        if not shown(child):
            continue
        a = lv.area_t()
        child.get_coords(a)
        x1, y1, x2, y2 = a.x1, a.y1, a.x2, a.y2
        if clip:
            x1, y1 = max(x1, clip[0]), max(y1, clip[1])
            x2, y2 = min(x2, clip[2]), min(y2, clip[3])
        if x2 >= x1 and y2 >= y1:
            out.append((child, x1, y1, x2, y2))
        inner = clip
        if child.has_flag(lv.obj.FLAG.SCROLLABLE) and child.get_scroll_dir() != lv.DIR.ALL:
            inner = (x1, y1, x2, y2)  # set to scroll one way: a list or a text
        boxes(child, out, inner)
    return out


def strays(root, w, h, lay):
    """What shows outside the area, outside the circle or under the Home button."""
    bad = []
    r = w / 2
    for obj, x1, y1, x2, y2 in boxes(root, []):
        if (x2 - x1 + 1, y2 - y1 + 1) == (w, h):
            continue  # the call card's backdrop fills the area
        where = "%d,%d-%d,%d" % (x1, y1, x2, y2)
        if x1 < -SLACK or y1 < -SLACK or x2 > w - 1 + SLACK or y2 > h - 1 + SLACK:
            bad.append("off the area: " + where)
            continue
        if not lay.round:
            continue
        for x, y in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
            if ((x + 0.5 - r) ** 2 + (y + 0.5 - r) ** 2) ** 0.5 > r + SLACK:
                bad.append("outside the circle: " + where)
                break
        else:
            hx, hy, d = lay.home
            if x1 < hx + d and x2 >= hx and y1 < hy + d and y2 >= hy:
                bad.append("under the Home button: " + where)
    return bad


def noop(*args):
    pass


ON = {k: noop for k in ("play", "next", "previous", "seek", "repeat", "shuffle", "volume", "answer", "hangup",
                        "mute", "route", "phone")}
TEXTS = [{"handle": "1", "sender": "Sam Okonkwo-Fairweather", "number": "+1 206 555 0177", "whole": True,
          "text": "Running ten minutes late. Save me a seat near the front? " * 6, "time": ""},
         {"handle": "2", "sender": "", "number": "+1 206 555 0112", "text": "Dinner at 7 still on?", "time": "",
          "whole": False}]
PHONE_ON = {"contacts": lambda offset, count: [{"name": "Jordan Lee", "numbers": [("555 0143", "cell")]}],
            "recents": lambda offset, count: [{"name": "", "numbers": [], "call": "missed"}],
            "dial": noop, "texts": lambda: TEXTS, "read": lambda t: t, "reply": noop}
LINK = {"codec": "SBC", "sample_rate": 44100, "channel_mode": "joint stereo", "battery": "normal",
        "rssi_delta": -12}

for w, h, round_, switch in AREAS:
    root = lv.obj(lv.screen_active())
    root.remove_style_all()
    root.set_pos(0, 0)
    root.set_size(w, h)
    scr = screenmod.Screen(root, (w, h), ON, switch=switch, round_=round_)
    lay = scr.lay
    if switch:
        screenmod.calls_switch(_Scope(root), False, noop, lay)
    size = "%dx%d%s" % (w, h, " round" if round_ else "")

    def look(state, root=root, w=w, h=h, lay=lay, size=size):
        root.update_layout()
        bad = strays(root, w, h, lay)
        check("%s, %s: everything inside" % (size, state), not bad, "; ".join(bad[:4]))

    scr.show_pairing("pydevices-speaker", "0000")
    look("pairing")
    scr.show_source("Galaxy S21", LINK)
    scr.show_phone(4, 3, True)
    scr.show_track("Paper Satellites (Extended Mix) and a title longer than any screen",
                   "The Low Hum", "Orbit Theory", 1, 14, "Electronic")
    scr.show_status("playing")
    scr.show_modes("single", "all")
    scr.show_position(61000, 365000)
    scr.show_volume(80)
    scr.show_pad(True)
    look("playing")
    check("%s: the title, transport and volume show" % size,
          shown(scr.title) and shown(scr.play.obj) and shown(scr.prev.obj) and shown(scr.next.obj)
          and shown(scr.vol))
    scr.show_modes(None, None)
    look("playing, no modes")
    scr.show_call("incoming", "+1 206 555 0143", "Galaxy S21", False, False, True)
    look("ringing")
    scr.show_call("active", "+1 206 555 0143", "Galaxy S21", True, False, True)
    scr.show_call_time(61000)
    look("on a call")
    check("%s: all three call buttons are at least 36 pixels across" % size,
          all(shown(b.obj) and min(b.obj.get_width(), b.obj.get_height()) >= 36
              for b in (scr.mute, scr.route, scr.hang)))
    if w == 170:
        scr.show_call("active", "Sam", "Sam's Galaxy S21 Ultra 5G", True, False, False)
        look("on a call without a microphone")
        note = scr.call_note
        check("%s: the call note fits above the buttons" % size,
              note.get_y() + note.get_height() <= note.get_parent().get_height())
    scr.show_call(None, None, None, False, False, True)
    card = phonemod.text_banner(root, (w, h), noop, lay)
    card.show("Text from %s" % phonemod.who(TEXTS[0]), detail=TEXTS[0]["text"], item=TEXTS[0])
    look("a new text's card")
    card.hide()
    scope = _Scope(root, (w, h))
    panel = phonemod.Phone(scope, PHONE_ON, lay)
    panel.number = "+1 206 555 0143 2222"
    panel.open("keypad")
    look("the keypad")
    panel.open("contacts")
    scope.run_pending()
    look("contacts")
    panel.open("recents")
    scope.run_pending()
    look("recent calls")
    panel.open("texts")
    look("the texts")
    panel.open(text=TEXTS[0])
    look("a text open")
    panel.tick(True)
    look("a text open, typing")
    panel.close()
    root.clean()

    volume = []
    remote_on = dict(ON, louder=lambda: volume.append(1), quieter=lambda: volume.append(-1))
    remote = screenmod.Screen(root, (w, h), remote_on, round_=round_)
    remote.show_idle("Phone")
    look("media remote")
    down, up = remote.volume_buttons
    check("%s: the volume buttons replace the slider" % size,
          shown(down) and shown(up) and not shown(remote.vol))
    down.send_event(lv.EVENT.CLICKED, None)
    up.send_event(lv.EVENT.CLICKED, None)
    check("%s: the volume controls send two steps" % size, volume == [-1, 1])
    root.delete()

print("FAILED: %d" % len(failures) if failures else "ALL PASSED")
sys.exit(1 if failures else 0)
