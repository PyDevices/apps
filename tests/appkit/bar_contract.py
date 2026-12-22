# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app's status bar on real LVGL with no window, over endpointkit's fakes.

Apps from ``sample_bar`` run through a real Launcher with ``Shell(bar=True)``:
one under the bar with an item of its own, one that takes the whole screen,
and one that opens the picker and the on-screen keyboard. Each check reads
the bar's items, the app's area and what the Shell holds.

    python tests/appkit/bar_contract.py
    micropython tests/appkit/bar_contract.py

endpointkit, icons and (on CPython) ttfio come from the omnipython checkout
`_harness` finds (``OMNIPYTHON_LIB``, or one beside this repository).
``BAR_SHOTS=<folder>`` saves the screen as a raw RGB565 frame.
``BAR_PLANT=<name>`` breaks the bar one way from `PLANTS`, and the checks
must then fail. Exits 1 if a check fails, 2 if something it needs isn't there.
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
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS,
          _join(_OMNI, "packages", "endpointkit"), _LIB]
# On MicroPython icons and ttfio come built in, so the font stays in flash and off the heap.
if sys.implementation.name != "micropython":
    _PATHS.insert(3, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))   # ttfio over freetype-py
sys.path[:0] = _PATHS

try:
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
    from endpointkit import fake
except ImportError as e:
    print("can't run the bar checks:", e)
    sys.exit(2)

import _headless

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = 480, 320
SHOTS = os.getenv("BAR_SHOTS")

# A board config with a battery behind an ADC: 3.75 V is half full. Setting
# ``gauge`` makes it a fuel gauge instead. Like the battery drivers, it gives
# ``voltage``, ``percent`` and ``charging`` as properties.
class _Battery:
    def __init__(self):
        self.volts = 3.75
        self.gauge = None
        self.charge = False

    @property
    def voltage(self):
        return self.volts

    @property
    def percent(self):
        return self.gauge

    @property
    def charging(self):
        return self.charge


class _Board:
    pass


board = _Board()
cell = _Battery()
board.battery = lambda: cell
sys.modules["board_peripherals"] = board
# No display driver or BOOT button: only the display made here.
sys.modules["board_config"] = _Board()

_headless.display(SW, SH)
_headless.pointer()

from applibs.ui import bar as B  # noqa: E402

# No settings.json here: the clock reads as it does by default.
B.clock._read_settings = lambda: {}
from applibs.app import keys  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from applibs.app import connections  # noqa: E402
from applibs.ui import glass  # noqa: E402

# The fakes are this device: the Shell registers no real provider beside them.
connections.register = lambda registry=None: []
from applibs.app import boardshell as touch  # noqa: E402
from applibs.ui import look as ui  # noqa: E402

# The board's theme goes on once, before any shell; the shells made later
# leave it, and hover's layer over it, as they are.
ui.apply_theme()
from appdev import App  # noqa: E402
from sample_bar import seen  # noqa: E402
import _mirror_standin  # noqa: E402

# -- plants: each must make a check fail -------------------------------------


def _plant_redraws_all():
    real = B.Bar._draw
    B.Bar._draw = lambda self, item, force=False: real(self, item, True)


def _plant_polls_whole():
    B.Bar._step = B.Bar.tick


def _plant_root_under_bar():
    Shell.make_root = lambda self, scope: scope.screen()


def _plant_items_stay():
    real = B.Bar.add
    B.Bar.add = lambda self, item, owner=None: real(self, item)


def _plant_overlays_die():
    import applibs.app.scope

    applibs.app.scope.keep = lambda obj: obj


def _plant_home_everywhere():
    B.Bar.set_home = lambda self, visible: None


def _plant_no_way_home():
    Shell._corner_home = lambda self, scope: False


def _plant_mirror_hidden():
    # A mirror left running never shows on the bar.
    B.cast_item = lambda registry, on_click=None: B.Item("cast", lambda: None)


def _plant_gauge_ignored():
    # The bar reads only the voltage, never a fuel gauge's percent.
    B._battery_percent = lambda source: max(0, min(100, int((source.voltage - 3.3) * 100 / 0.9))) if source.voltage is not None else None


def _plant_status_over_title():
    # The title keeps its whole width, whatever the status line needs.
    B.Bar._fit_header = lambda self: self.title.set_width(self._title_w)


def _plant_header_kept():
    # What one app put in the bar's header stays for the next.
    B.Bar._clear_header = lambda self: None


def _plant_row_always():
    # The status row shows as soon as an app opens, text or not.
    real = B.Bar.open

    def opened(self, title, status=True):
        out = real(self, title, status)
        if status and self.under is not None:
            self.under.remove_flag(lv.obj.FLAG.HIDDEN)
        return out

    B.Bar.open = opened


def _plant_row_never():
    # Asking for the status line never brings the row in.
    B.Bar.status_row = lambda self: self._new_status()


def _plant_row_late():
    # The row comes in, but the app's area makes room for it a frame later,
    # after the app has placed its screen.
    def late(self):
        st = self._new_status()
        self.under.remove_flag(lv.obj.FLAG.HIDDEN)
        self._late = lv.timer_create(lambda t: self._on_change(True), 0, None)
        self._late.set_repeat_count(1)
        return st

    B.Bar.status_row = late


def _plant_items_left_to_right():
    # The items go in from the left, as added, the way the cap's do.
    def place(self, item, box, parent):
        index = 0
        for other in self.items:
            if other is item:
                break
            shown = self._shown.get(other.name)
            if shown is not None and shown[0].get_parent() == parent:
                index += 1
        box.move_to_index(index)

    B.Bar._place = place


def _plant_home_untitled():
    # Home gets no title and no header on the bar.
    from applibs.app.shell import Shell as S

    S.home_title = lambda self: ""
    real = S._title
    S._title = lambda self, scope: None if scope.name == self.launcher.home else real(self, scope)


def _plant_round_row_off():
    # The round title row runs edge to edge, out past the circle.
    from applibs.app import boardshell as touch

    touch.round_row = lambda size, y, margin=4: (0, size)


def _plant_touch_header_behind_bar():
    from applibs.app import boardshell as touch

    touch.TouchShell.bar_area = lambda self, screen: screen


def _plant_home_wide():
    # The corner Home button as it was: as wide as the header's.
    real = glass.button

    def wide(parent, icon, size, radius=None):
        b = real(parent, icon, size, radius)
        b.set_width(128)
        return b

    glass.button = wide


def _plant_home_opaque():
    # The corner Home button hides the app behind it.
    real = glass.button

    def opaque(parent, icon, size, radius=None):
        b = real(parent, icon, size, radius)
        b.set_style_bg_opa(lv.OPA.COVER, 0)
        return b

    glass.button = opaque


def _plant_home_icon_corner():
    # The icon sits in the button's top left corner.
    real = glass._icon

    def cornered(obj, icon):
        image = real(obj, icon)
        image.align(lv.ALIGN.TOP_LEFT, 0, 0)
        return image

    glass._icon = cornered


def _plant_clock_24h():
    # The clock as it was: 24-hour whatever Settings says.
    B.clock.clock_text = lambda hour, minute, ampm=True: "%02d:%02d" % (hour, minute)


def _plant_calls_are_headphones():
    # The audio icon as it was: headphones for any label with "phone" in it.
    def audio_item(registry, on_click=None):
        def read():
            out = registry.selected("audio.out")
            if not out:
                return ("volume_off", None) if registry.providers("audio.out") else None
            return ("headphones" if "phone" in out[0].label.lower() else "volume_up"), None

        return B.Item("audio", read, on_click=on_click)

    B.audio_item = audio_item


def _plant_audio_unchosen_hidden():
    # The audio icon as it was: only once an output is chosen.
    def audio_item(registry, on_click=None):
        def read():
            out = registry.selected("audio.out")
            return ("volume_up", None) if out else None

        return B.Item("audio", read, on_click=on_click)

    B.audio_item = audio_item


def _plant_alarm_hidden():
    B.alarm_item = lambda: B.Item("alarm", lambda: None)


def _plant_listening_hidden():
    real = B.link_item

    def link_item(text=True, on_click=None):
        item = real(text, on_click)
        read = item.read
        item.read = lambda: (lambda v: None if v is not None and v[0] == "hearing" else v)(read())
        return item

    B.link_item = link_item


PLANTS = {
    "clock_24h": _plant_clock_24h,
    "audio_unchosen_hidden": _plant_audio_unchosen_hidden,
    "alarm_hidden": _plant_alarm_hidden,
    "calls_are_headphones": _plant_calls_are_headphones,
    "listening_hidden": _plant_listening_hidden,
    "redraws_all": _plant_redraws_all,
    "polls_whole": _plant_polls_whole,
    "root_under_bar": _plant_root_under_bar,
    "items_stay": _plant_items_stay,
    "overlays_die": _plant_overlays_die,
    "home_everywhere": _plant_home_everywhere,
    "no_way_home": _plant_no_way_home,
    "touch_header_behind_bar": _plant_touch_header_behind_bar,
    "status_over_title": _plant_status_over_title,
    "header_kept": _plant_header_kept,
    "row_always": _plant_row_always,
    "row_never": _plant_row_never,
    "row_late": _plant_row_late,
    "home_untitled": _plant_home_untitled,
    "items_left_to_right": _plant_items_left_to_right,
    "round_row_off": _plant_round_row_off,
    "mirror_hidden": _plant_mirror_hidden,
    "gauge_ignored": _plant_gauge_ignored,
    "home_wide": _plant_home_wide,
    "home_opaque": _plant_home_opaque,
    "home_icon_corner": _plant_home_icon_corner,
}
plant = os.getenv("BAR_PLANT")
if plant:
    PLANTS[plant]()


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def coords(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2 - a.x1 + 1, a.y2 - a.y1 + 1


def pixel(x, y):
    """``(r, g, b)`` of the frame at *x*, *y*, each 0 to 255."""
    i = (y * SW + x) * 2
    v = _headless._state["frame"][i] | (_headless._state["frame"][i + 1] << 8)
    return ((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31


def glass_home(b, who, root=None):
    """The corner Home button *b* is a square of glass, Huey's Perch's size,
    with the Home icon at its middle; over *root*, the app shows through it."""
    x, y, w, h = coords(b)
    side = glass.side(SW, SH)
    check(w == h == side, "%s corner Home button is a square, %d a side: %r" % (who, side, (w, h)))
    opa = b.get_style_bg_opa(0)
    check(opa == glass.GLASS_OPA, "%s corner Home button is glass, %d of 255: %r" % (who, glass.GLASS_OPA, opa))
    icon = b.get_child(0) if b.get_child_count() == 1 else None
    if icon is None:
        check(False, "%s corner Home button holds one icon: %r" % (who, b.get_child_count()))
    else:
        ix, iy, iw, ih = coords(icon)
        dx, dy = (ix + iw // 2) - (x + w // 2), (iy + ih // 2) - (y + h // 2)
        check(abs(dx) <= 1 and abs(dy) <= 1, "%s Home icon is at the button's middle: off by %r" % (who, (dx, dy)))
    if root is not None:
        # A red app: through the glass it's darker and bluer, but still red.
        root.set_style_bg_color(lv.color_hex(0xFF0000), 0)
        root.set_style_bg_opa(lv.OPA.COVER, 0)
        lv.obj.invalidate(lv.screen_active())
        _headless.refresh()
        r, g, bl = pixel(x + w // 2, y + 3)
        check(60 <= r <= 160 and bl >= 24, "%s app shows through the Home button: %r at its top" % (who, (r, g, bl)))


def tap(obj):
    x, y, w, h = coords(obj)
    _headless.touch(x + w // 2, y + h // 2, True, 50)
    _headless.touch(x + w // 2, y + h // 2, False, 50)


def icon_of(b, name):
    for n, icon, text in b.status():
        if n == name:
            return icon
    return None


def text_of(b, name):
    for n, icon, text in b.status():
        if n == name:
            return text
    return None


# -- a launcher with the bar ----------------------------------------------------

# An app that doesn't close cleanly makes the launcher restart the program;
# here that's recorded and refused, so the run carries on and the check says so.
restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart

fakes = fake.bench(endpointkit.registry, delay=1)
la = L.Launcher(App.current() or App(), {"framed": "sample_bar.framed", "whole": "sample_bar.whole",
                                         "chooser": "sample_bar.chooser"}, home="whole")
la.info["whole"] = {"bar": "none"}
shell = Shell(la, bar=True)
la.shell = shell
bar = shell.bar
check(bar is not None and shell.home_button is None, "bar=True makes the bar, with Home on it, not the corner button")
check(bar.height == B.height_for(SW, SH) == B.SHORT, "a 320-tall screen gets the short bar: %r" % (bar.height,))
check(coords(bar.root) == (0, 0, SW, bar.height), "the bar is the top strip: %r" % (coords(bar.root),))
check(B.height_for(800, 480) == B.TALL and B.height_for(320, 240) == B.SHORT, "480 tall and up gets the tall bar")
check([i.name for i in bar.items] == ["clock", "net", "bluetooth", "audio", "cast", "battery", "ringing", "alarm", "received", "link"],
      "the built-in items this device has: %r" % ([i.name for i in bar.items],))
clock = text_of(bar, "clock")
check(clock is not None and clock[-3:] in (" AM", " PM") and clock[-6] == ":", "the clock is 12-hour: %r" % (clock,))
B.clock._hour24 = True  # what Settings' 24-hour switch leaves
bar.tick()
clock = text_of(bar, "clock")
check(clock is not None and len(clock) == 5 and clock[2] == ":", "and 24-hour once it's on: %r" % (clock,))
B.clock._hour24 = False
bar.tick()
check(B.clock.clock_text(0, 5) == "12:05 AM" and B.clock.clock_text(12, 0) == "12:00 PM"
      and B.clock.clock_text(23, 59, ampm=False) == "11:59", "midnight, noon and the cap's short form")
check(icon_of(bar, "net") == "wifi", "connected over Wi-Fi: %r" % (icon_of(bar, "net"),))
check(icon_of(bar, "battery") == "battery_3_bar" and text_of(bar, "battery") == "50%",
      "half a battery from its voltage: %r %r" % (icon_of(bar, "battery"), text_of(bar, "battery")))
check(icon_of(bar, "audio") == "volume_off" and icon_of(bar, "bluetooth") is None,
      "outputs but none chosen: sound off, to tap and pick one: %r" % (icon_of(bar, "audio"),))
check(B.audio_item(endpointkit.Registry()).read() is None, "a device with no audio out shows no audio icon")


class _BoardOut(endpointkit.Provider):
    # The board's own speaker, as audiodev.endpoints.BoardAudio lists it.
    def __init__(self):
        endpointkit.Provider.__init__(self, "audio.out", "board-out", ())

    def scan(self):
        return [self.endpoint("main", "Built-in audio", endpointkit.AVAILABLE)]


own = endpointkit.Registry()
own.register(_BoardOut())
own.poll()
check(B.audio_item(own).read() == ("volume_up", None),
      "none chosen on a board with its own speaker plays there: %r" % (B.audio_item(own).read(),))

la.switch("framed")
scope = seen["framed"]
check(scope.bar is bar and bar.is_shown(), "an app gets the bar on its scope, showing")
check(scope.rect == (0, bar.height, SW, SH - bar.height), "and the screen below it: %r" % (scope.rect,))
check(scope.header is bar.header and bar.title.get_text() == "framed", "its title is on the bar: %r" % (bar.title.get_text(),))
check(bar.home is not None and not bar.home.has_flag(lv.obj.FLAG.HIDDEN), "Home shows away from home")
check(icon_of(bar, "casting") == "cast" and text_of(bar, "casting") == "Den", "the app's own item is on the bar")
# From the right edge in: the connections button, the clock, the network,
# then the rest in the order added, and the app's own item furthest in.
order = [bar.connections] + [bar._shown[n][0] for n in ("clock", "net", "battery", "casting")]
xs = [coords(o)[0] for o in order]
check(xs == sorted(xs, reverse=True) and len(set(xs)) == len(xs),
      "right to left: connections, clock, network, battery, the app's item: %r" % (xs,))
x, y, w, h = coords(bar.connections)
check(x + w == SW - 4, "the connections button is at the right edge: %r" % ((x, w),))
labels = [s[2] for s in bar._shown.values() if s[2] is not None]
check(labels and all(lb.get_style_text_color(0).red == 0xFF and lb.get_style_text_color(0).blue == 0xFF
                     for lb in labels), "the bar's text is in its own colour, not the theme's")
_headless.refresh()
if SHOTS:
    _headless.save_raw(_join(SHOTS, "bar.raw"), SW, SH)

# Hidden for a while, the app's area grows to the whole screen, and back.
scope.bar.hide()
check(not bar.is_shown() and scope.rect == (0, 0, SW, SH), "hide gives the app the whole screen: %r" % (scope.rect,))
scope.bar.show()
check(bar.is_shown() and scope.rect == (0, bar.height, SW, SH - bar.height), "show gives the strip back: %r" % (scope.rect,))

# The items follow endpointkit, and only what changed is redrawn.
net_box = bar._shown["net"][0]
bar.tick()
check(bar._shown["net"][0] == net_box, "an item that didn't change isn't redrawn")
fakes["wlan"].set_state("home", endpointkit.AVAILABLE)
bar.tick()
check(icon_of(bar, "net") == "wifi_off", "Wi-Fi dropping shows: %r" % (icon_of(bar, "net"),))
fakes["wlan"].set_state("home", endpointkit.CONNECTED)
bar.tick()
# A device with no network endpoints, such as a desktop, shows none.
check(B.net_item(endpointkit.Registry()).read() is None, "no network endpoints shows no network icon")
# The bar's own timer asks a share of the providers at a time, so no tick
# holds a board for the whole poll.
asked = []
_poll = endpointkit.registry.poll
endpointkit.registry.poll = lambda spread=1: asked.append((spread, _poll(spread=spread)))
settle(B.TICK_MS)
del endpointkit.registry.poll
check(len(asked) >= B.SPREAD - 1 and set(a[0] for a in asked) == {B.SPREAD},
      "the bar's timer polls a 1/%d share each step: %r" % (B.SPREAD, asked))
endpointkit.select("audio.out", "i2s:0")
check(icon_of(bar, "audio") == "headphones", "choosing the jack shows at once: %r" % (icon_of(bar, "audio"),))


class _Out:
    def __init__(self, label):
        self.label = label


class _Chosen:
    # A registry with these outputs chosen, by their labels.
    def __init__(self, *labels):
        self.labels = labels

    def selected(self, kind):
        return [_Out(label) for label in self.labels]

    def providers(self, kind):
        return []


icon = B.audio_item(_Chosen("S31-Box", "Phone calls over Bluetooth")).read()
check(icon == ("volume_up", None), "a speaker beside the calls output is a speaker: %r" % (icon,))
icon = B.audio_item(_Chosen("S31-Box, as a headset")).read()
check(icon == ("headphones", None), "a headset is headphones: %r" % (icon,))
endpointkit.select("audio.out", ["a2dp:spk"])
bar.tick()
check(icon_of(bar, "bluetooth") == "bluetooth", "a chosen Bluetooth speaker shows Bluetooth")
fakes["a2dp"].set_state("spk", endpointkit.CONNECTED)
bar.tick()
check(icon_of(bar, "bluetooth") == "bluetooth_connected", "and connected when it connects")
endpointkit.select("audio.out", None)
check(icon_of(bar, "audio") == "volume_off", "letting it go shows sound off again: %r" % (icon_of(bar, "audio"),))

# A mirror left on shows on every screen, with "viewing" while someone watches.
mirror = endpointkit.registry.register(_mirror_standin.Mirror())
endpointkit.registry.poll()
bar.tick()
check(icon_of(bar, "cast") is None, "a mirror that isn't on shows nothing: %r" % (icon_of(bar, "cast"),))
endpointkit.select("cast.target", "mirror:browser")
endpointkit.registry.poll()
bar.tick()
check(icon_of(bar, "cast") == "cast" and text_of(bar, "cast") is None,
      "a mirror on shows the cast icon: %r %r" % (icon_of(bar, "cast"), text_of(bar, "cast")))
mirror.watch()
endpointkit.registry.poll()
bar.tick()
check(text_of(bar, "cast") == "viewing", "and viewing while a browser watches: %r" % (text_of(bar, "cast"),))
endpointkit.select("cast.target", None)
endpointkit.registry.poll()
bar.tick()
check(icon_of(bar, "cast") is None, "letting it go takes the icon away")

# A call ringing on the Bluetooth speaker shows who's calling over any app.
# Tapping the item calls the shell's ringing callback.
from applibs.app import linkapps, services  # noqa: E402


class _Speaker:
    who = None

    def ringing(self):
        return self.who

    def stop(self):
        pass


speaker = _Speaker()
services._running["btspeaker"] = speaker
bar.tick()
check(icon_of(bar, "ringing") is None, "a speaker with nothing ringing shows nothing: %r" % (icon_of(bar, "ringing"),))
speaker.who = "Sam"
bar.tick()
check(icon_of(bar, "ringing") == "call" and text_of(bar, "ringing") == "Sam",
      "a ringing call shows, with who's calling: %r %r" % (icon_of(bar, "ringing"), text_of(bar, "ringing")))
speaker.who = ""
bar.tick()
check(text_of(bar, "ringing") == "Call", "a caller the phone doesn't name is a Call: %r" % (text_of(bar, "ringing"),))
rung = []
ringing_bar = B.Bar(on_ringing=lambda: rung.append("call"), tick_ms=0)
ringing_bar.tick()
tap(ringing_bar._shown["ringing"][0])
check(rung == ["call"], "tapping the call invokes the ringing callback once: %r" % (rung,))
ringing_bar.close()
speaker.who = None
bar.tick()
check(icon_of(bar, "ringing") is None, "answered or gone, it leaves the bar")
del services._running["btspeaker"]

# An alarm set to ring shows an alarm clock whatever app is open; while it
# rings, the bell has the bar instead.


class _Alarms:
    ring = None
    next = None

    def ringing(self):
        return self.ring

    def armed(self):
        return self.next

    def stop(self):
        pass


alarm_svc = _Alarms()
services._running["alarms"] = alarm_svc
bar.tick()
check(icon_of(bar, "alarm") is None, "no alarm on shows nothing: %r" % (icon_of(bar, "alarm"),))
alarm_svc.next = {"id": 1, "hour": 7, "minute": 0, "label": ""}
bar.tick()
check(icon_of(bar, "alarm") == "alarm_on", "an armed alarm shows: %r" % (icon_of(bar, "alarm"),))
alarm_svc.ring = {"id": 1, "since": 0, "label": "", "time": "07:00"}
bar.tick()
check(icon_of(bar, "alarm") is None and icon_of(bar, "ringing") == "alarm",
      "while it rings, the bell instead: %r %r" % (icon_of(bar, "alarm"), icon_of(bar, "ringing")))
alarm_svc.ring = alarm_svc.next = None
bar.tick()
check(icon_of(bar, "alarm") is None, "with none left on it leaves the bar")
del services._running["alarms"]

# A file coming in over Bluetooth shows whatever app is open: while it
# comes, then its name for a while once it's saved.


class _Files:
    shown = None
    on = False

    def notice(self):
        return self.shown

    def listening(self):
        return self.on

    def stop(self):
        pass


files = _Files()
services._running["btfiles"] = files
bar.tick()
check(icon_of(bar, "received") is None, "Receive files with nothing coming shows nothing")
files.shown = ("download_done", "photo.jpg")
bar.tick()
check(icon_of(bar, "received") == "download_done" and text_of(bar, "received") == "photo.jpg",
      "a saved file shows with its name: %r %r" % (icon_of(bar, "received"), text_of(bar, "received")))
files.shown = None
bar.tick()
check(icon_of(bar, "received") is None, "after a while it leaves the bar")
del services._running["btfiles"]

# A ring at the door, or the baby monitor's sound, shows whatever app is
# open; the door comes first when both have something to say.
door = _Files()
monitor = _Files()
services._running["doorbell"] = door
services._running["babymonitor"] = monitor
bar.tick()
check(icon_of(bar, "link") is None, "the listeners with nothing to say show nothing")
monitor.shown = ("child_care", "Sound")
bar.tick()
check(icon_of(bar, "link") == "child_care" and text_of(bar, "link") == "Sound",
      "the monitor's sound shows: %r %r" % (icon_of(bar, "link"), text_of(bar, "link")))
door.shown = ("doorbell", "Someone's at the door")
bar.tick()
check(icon_of(bar, "link") == "doorbell", "a ring shows over the monitor's sound: %r" % (icon_of(bar, "link"),))
door.shown = monitor.shown = None
bar.tick()
check(icon_of(bar, "link") is None, "once they're quiet it leaves the bar")
monitor.on = True
bar.tick()
check(icon_of(bar, "link") == "hearing" and text_of(bar, "link") is None,
      "a listener listening shows an ear: %r %r" % (icon_of(bar, "link"), text_of(bar, "link")))
monitor.shown = ("child_care", "Sound")
bar.tick()
check(icon_of(bar, "link") == "child_care", "and its sound shows over it: %r" % (icon_of(bar, "link"),))
monitor.shown = None
monitor.on = False
bar.tick()
check(icon_of(bar, "link") is None, "stepped aside, it leaves the bar")
del services._running["doorbell"]
del services._running["babymonitor"]
cell.volts = None
for _ in range(30):
    bar.tick()
check(icon_of(bar, "battery") is None, "a battery that reads nothing leaves the bar")
cell.volts = 4.2
cell.gauge = 80
for _ in range(30):
    bar.tick()
check(icon_of(bar, "battery") == "battery_5_bar" and text_of(bar, "battery") == "80%",
      "a fuel gauge's percent wins over the voltage: %r %r" % (icon_of(bar, "battery"), text_of(bar, "battery")))
cell.charge = True
for _ in range(30):
    bar.tick()
check(icon_of(bar, "battery") == "battery_charging_full", "and charging shows: %r" % (icon_of(bar, "battery"),))
cell.gauge = None
cell.charge = False

# The connections button opens the picker.
tap(bar.connections)
check(shell.picker is not None and shell.picker.is_open(), "the connections button opens the picker")
shell.picker.close()

# The app wanting the whole screen gets it, and the first app's item goes with it.
la.switch("whole")
settle()
scope = seen["whole"]
check(not bar.is_shown() and scope.rect == (0, 0, SW, SH), '"bar": "none" gets the whole screen: %r' % (scope.rect,))
check(bar.home is not None and bar.home.has_flag(lv.obj.FLAG.HIDDEN), "and on the home screen there's no Home")
check(all(i.name != "casting" for i in bar.items), "a closed app's item leaves the bar")
check(restarts == [], "and nothing on the bar holds the closed app: %r" % (restarts,))

# Home goes home.
la.switch("framed")
settle()
tap(bar.home)
# The launcher switches from a timer on the real clock: wait for it, up to 3 s.
import time  # noqa: E402

for _ in range(60):
    if la.current == "whole":
        break
    time.sleep(0.05)
    settle(40)
check(la.current == "whole", "Home on the bar goes home: %r" % (la.current,))

# The picker and the keyboard, first made while an app ran, outlive it.
la.switch("chooser")
settle()
picker = shell.picker
board_kb = keys.keyboard()
la.switch("framed")
settle()
alive = True
try:
    picker.root.get_child_count()
    board_kb.get_child_count()
except Exception:
    alive = False
check(alive and picker.root.get_parent() is not None, "the picker and keyboard survive the app that opened them")
if alive:
    got = shell.open_picker("audio.out")
    check(got.is_open() and got.kind == "audio.out", "and the picker opens again")
    got.close()

# A bad "bar" value is refused by name.
la.info["framed"] = {"bar": "sometimes"}
try:
    shell.bar_mode(seen["framed"])
    said = None
except ValueError as e:
    said = str(e)
check(said is not None and "sometimes" in said, "an unknown bar value says so: %r" % (said,))
la.info["framed"] = {}

# The compact cap: the clock, the network and the battery, and a tap opens the picker.
opened = []
cap = B.Bar(compact=True, on_picker=opened.append, tick_ms=0)
check([i.name for i in cap.items] == ["clock", "net", "battery", "ringing", "alarm", "received", "link"], "the cap's items: %r" % ([i.name for i in cap.items],))
x, y, w, h = coords(cap.root)
check(w < SW // 2 and y >= 0, "the cap is small, at the top: %r" % ((x, y, w, h),))
tap(cap.root)
check(opened == [None], "tapping the cap opens the picker: %r" % (opened,))
cap.close()

# An app that takes the whole screen, away from home, keeps a way home: the
# corner button, since the bar and its Home are hidden.
la.info["chooser"] = {"bar": "none"}
la.switch("chooser")
settle()
corner = shell.home_button
check(corner is not None and not corner.has_flag(lv.obj.FLAG.HIDDEN) and not bar.is_shown(),
      '"bar": "none" away from home gets the corner Home button')
if corner is not None:
    glass_home(corner, "the Shell's")
la.info["chooser"] = {}
la.switch("framed")
settle()
check(corner is None or corner.has_flag(lv.obj.FLAG.HIDDEN), "under the bar the corner button hides again")
la.switch("whole")
settle()

# Under the compact cap the bar has no Home: every app away from home gets
# the corner button, and the whole screen.
la.shell = None
bar.close()
if corner is not None:
    corner.add_flag(lv.obj.FLAG.HIDDEN)   # the old shell's, left alone
real_min = B.FULL_MIN
B.FULL_MIN = (SW + 1, SH)
small = Shell(la, bar=True)
la.shell = small
B.FULL_MIN = real_min
la.switch("framed")
settle()
scope = seen["framed"]
check(small.bar.compact and small.bar.home is None, "a narrow screen gets the cap, with no Home on it")
check(scope.rect == (0, 0, SW, SH), "under the cap the app gets the whole screen: %r" % (scope.rect,))
check(small.home_button is not None and not small.home_button.has_flag(lv.obj.FLAG.HIDDEN),
      "and the corner Home button")
la.switch("whole")
settle()
check(small.home_button.has_flag(lv.obj.FLAG.HIDDEN), "which hides on the home screen")

# the board shell under the bar: the title and the status line are on the
# bar, and the app has everything below it; hiding the bar gives it all.
la.shell = None
small.bar.close()
small.home_button.add_flag(lv.obj.FLAG.HIDDEN)
la.info["whole"] = {}   # Home under the bar, as a board's is
board_shell = touch.TouchShell(la)
la.shell = board_shell
tb = board_shell.bar

check(tb is not None and board_shell.home_button is None, "TouchShell shows the bar by default")
la.switch("framed")
settle()
scope = seen["framed"]
check(scope.rect == (0, tb.height, SW, SH - tb.height), "TouchShell's app area is right below the bar: %r" % (scope.rect,))
check(scope.header is tb.header and coords(scope.header)[1] == 0 and coords(scope.header)[3] == tb.height,
      "its header is a stretch of the bar: %r" % (coords(scope.header),))
check(scope.status is tb.status_line and coords(scope.status)[1] < tb.height, "and so is its status line")
scope.bar.hide()
check(scope.rect == (0, 0, SW, SH), "hiding the bar gives the app the whole screen: %r" % (scope.rect,))
scope.bar.show()

# A long title and a long status line: the title ends in dots first, down to
# TITLE_MIN, and the two never overlap; both stay inside the header.
# The 24-hour clock is as wide at any hour, so the header's room doesn't
# hang on the time the test runs.
B.clock._hour24 = True
tb._redraw()
la.info["framed"] = {"title": "A title far too long for any bar on any screen at all"}
la.switch("whole")
settle()
la.switch("framed")
settle()
scope = seen["framed"]
lv.label(scope.header).set_text("an app's own")   # gone when the next app opens
scope.status.set_text("a status line that is longer than most, and then some more")
settle()
hx, hy, hw, hh = coords(tb.header)
tx, ty, tw, th = coords(tb.title)
sx, sy, sw, sh = coords(scope.status)
check(tx + tw <= sx, "the title ends before the status line starts: title %r, status %r" % ((tx, tw), (sx, sw)))
check(tw >= B.TITLE_MIN - 1, "the title keeps TITLE_MIN: %r" % (tw,))
check(hx <= tx and sx + sw <= hx + hw, "both inside the header: %r %r %r" % ((hx, hw), (tx, tw), (sx, sw)))
scope.status.set_text("ok")
settle()
check(coords(tb.title)[2] > tw, "a short status line gives the title its room back: %r" % (coords(tb.title)[2],))
B.clock._hour24 = False
la.switch("whole")
settle()
check(tb.header.get_child_count() == 2 and tb.status_line is None,
      "Home's bar has the title, its icon and nothing an app left: %r" % (tb.header.get_child_count(),))
check(tb.title.get_text() == "" and tb.title_icon is not None and seen["whole"].header is tb.header,
      "Home's title is the Home icon, and its header is the bar's: %r" % (tb.title.get_text(),))
if tb.title_icon is not None:
    ix, iy, iw, ih = coords(tb.title_icon)
    hx, hy, hw, hh = coords(tb.header)
    check(ix == hx and iw == tb.icon and iy >= hy and iy + ih <= hy + hh,
          "the icon starts the header, at the bar's icon size: %r in %r" % ((ix, iy, iw, ih), (hx, hy, hw, hh)))
la.info["framed"] = {}
la.switch("framed")
settle()
check(tb.header.get_child_count() == 2 and tb.title.get_text() == "framed" and tb.title_icon is None,
      "the next app gets a clean header, without Home's icon: %r" % (tb.header.get_child_count(),))
la.switch("whole")
settle()
scope = seen["whole"]
check(scope.rect == (0, tb.height, SW, SH - tb.height), "TouchShell's home screen is below the bar: %r" % (scope.rect,))

# An app with no bar under TouchShell gets the whole screen and the corner
# Home button: glass, so the app shows through it, and a tap goes home.
if shell.picker is not None and shell.picker.is_open():
    shell.picker.close()   # the chooser's, left open above
la.info["framed"] = {"bar": "none"}
la.switch("framed")
settle()
hb = board_shell.home_button
check(hb is not None and not hb.has_flag(lv.obj.FLAG.HIDDEN) and not tb.is_shown(),
      'TouchShell gives a "bar": "none" app the corner Home button')
if hb is not None:
    glass_home(hb, "TouchShell's", seen["framed"].root)
    tap(hb)
    # The launcher switches from a multimer timer, which nothing runs here.
    check(la._pending == "whole", "a tap on it asks the launcher for home: %r" % (la._pending,))
    la._cancel_request()
la.info["framed"] = {}
la.switch("whole")
settle()

# A narrow screen: the status line has a row of its own under the bar,
# which shows the first time the app asks for it, and not before; the app's
# area makes room for it right then, before the app places anything.
la.shell = None
tb.close()
real_under = B.STATUS_ROW_UNDER
B.STATUS_ROW_UNDER = SW + 1
narrow = touch.TouchShell(la)
la.shell = narrow
B.STATUS_ROW_UNDER = real_under
la.switch("framed")
settle()
scope = seen["framed"]
nb = narrow.bar
check(nb.status_below and nb.under.has_flag(lv.obj.FLAG.HIDDEN) and scope.rect == (0, nb.height, SW, SH - nb.height),
      "an app that asks for no status keeps the whole area below the bar: %r" % (scope.rect,))
st = ui.status(scope)
row_h = nb.under.get_height()
check(st is not None and not nb.under.has_flag(lv.obj.FLAG.HIDDEN),
      "asking for the status line brings the row in under the bar")
check(scope.rect == (0, nb.height + row_h, SW, SH - nb.height - row_h),
      "and the app's area gives it room at once, before the app places anything: %r" % (scope.rect,))
st.set_text("joining")
settle()
row = coords(nb.under)
check(row[1] == nb.height and coords(st)[1] >= nb.height, "the status text is in the row: %r" % (row,))
check(scope.status is st, "asking again gives the same status line")
st.set_text("")
settle()
check(not nb.under.has_flag(lv.obj.FLAG.HIDDEN) and scope.rect[1] == nb.height + row[3],
      "the row stays while the app is open, so its area moves once: %r" % (scope.rect,))
scope.bar.hide()
check(nb.under.has_flag(lv.obj.FLAG.HIDDEN) and scope.rect == (0, 0, SW, SH), "hiding the bar hides the row too")
scope.bar.show()
check(not nb.under.has_flag(lv.obj.FLAG.HIDDEN) and scope.rect[1] == nb.height + row[3], "and showing it brings both back")
la.switch("whole")
settle()
check(nb.under.has_flag(lv.obj.FLAG.HIDDEN) and seen["whole"].rect[1] == nb.height,
      "Home has no status line, so no row: %r" % (seen["whole"].rect,))
la.switch("framed")
settle()
check(nb.under.has_flag(lv.obj.FLAG.HIDDEN) and seen["framed"].rect[1] == nb.height,
      "the next app starts without the row again: %r" % (seen["framed"].rect,))
# An app that can't run here says so with `ui.missing`, as it builds: its
# message and its "Hide from Home" button stay on the screen under the row.
scope = seen["framed"]
msg = ui.missing(scope, "no camera", "No camera here. This app needs a board with a camera, or a folder of pictures set as its source.")
settle()
hide = None
for i in range(scope.root.get_child_count()):
    c = scope.root.get_child(i)
    if c.get_child_count() == 1 and getattr(c.get_child(0), "get_text", lambda: "")() == "Hide from Home":
        hide = c
check(hide is not None, "ui.missing put a Hide from Home button on the app's area")
if hide is not None:
    hx, hy, hw, hh = coords(hide)
    check(hy >= scope.rect[1] and hy + hh <= SH, "the button is whole on the screen, below the row: %r in %r" % ((hx, hy, hw, hh), scope.rect))

# A round screen under the cap: the title row starts and ends inside the circle.
for size, y in ((240, touch.CAP_ROW), (360, touch.CAP_ROW), (240, 60)):
    x0, x1 = touch.round_row(size, y)
    r = size // 2
    inside = all((x - r) ** 2 + (y - r) ** 2 <= (r - 4) ** 2 for x in (x0, x1))
    check(inside and x1 - x0 > size // 2, "the row at y=%d on a %d px circle is inside it: %r" % (y, size, (x0, x1)))

print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
