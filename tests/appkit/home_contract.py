# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home's pages and the board's own apps, on real LVGL with no window.

The repository's own apps run through a real Launcher under the board's
TouchShell, on a 480x320 screen with the status bar, as on a board. Home has
a tab per category, the tabs as tall as the bar, and the Home icon as its
title with nothing else on the bar; the board's own apps (Info, Settings,
Show apps and Terminal) are on the System page and Gamepad on
Games. Each tile's title takes a second line, broken at a space or a hyphen,
when it's too long for one, and the tiles have 48 px icons, where a smaller
screen's keep 24 px. A tab with more apps than its grid holds has a page
for each eight (four on a round screen), with dots under the grid only
then; a swipe turns the pages, then the tab. Settings saves the board's name through boarddev, and Wi-Fi power
saving through a stand-in for wifi_manager, saying when it's the default.

    APPKIT_DATA=/tmp/home python tests/appkit/home_contract.py
    micropython tests/appkit/home_contract.py

``HOME_SHOTS=<folder>`` saves each screen as a raw RGB565 frame.
``HOME_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks must
then fail. Exits 1 if a check fails, 2 if something it needs isn't there.
"""

import json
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
    import boarddev
    import endpointkit
    import icons  # noqa: F401
    import lvgl as lv
    from endpointkit import fake
except ImportError as e:
    print("can't run the Home checks:", e)
    sys.exit(2)

import _headless  # noqa: E402

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = (int(n) for n in os.getenv("HOME_SIZE", "480x320").split("x"))  # a size to look at; the checks are for 480x320
SHOTS = os.getenv("HOME_SHOTS")


class _Board:
    pass


# No display driver, BOOT button or battery: only the display made here.
sys.modules["board_config"] = _Board()
sys.modules["board_peripherals"] = _Board()


class _WifiManager:
    """wifi_manager's power saving calls, over a choice kept here."""

    def __init__(self):
        self.chosen = None
        self.battery = False
        self.bluetooth = False

    def _settings(self):
        return {} if self.chosen is None else {"power_save": self.chosen}

    def _bluetooth_on(self):
        return self.bluetooth

    def power_save(self):
        return self.battery if self.chosen is None else self.chosen

    def set_power_save(self, on):
        self.chosen = on


wm = _WifiManager()
sys.modules["wifi_manager"] = wm
_headless.display(SW, SH)
_headless.pointer()

import time  # noqa: E402

from applibs.app import connections  # noqa: E402
from applibs.app import launcher as L  # noqa: E402
import multimer  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from appdev import App  # noqa: E402
from applibs.app import boardshell as touch  # noqa: E402
from applibs.ui import look as ui  # noqa: E402

class _AutoRegistry(endpointkit.Registry):
    policy = None
    recent = None

    def auto(self, kind):
        return self.policy.get(kind, True)

    def set_auto(self, kind, on):
        self.policy[kind] = on

    def last_auto(self, kind):
        return self.recent.get(kind)

    def arrived(self, kind, endpoint_id):
        previous = self.chosen(kind)
        self.recent[kind] = (endpoint_id, previous)
        self.select(kind, [endpoint_id] + (previous if kind != "audio.in" else []))
        self._notify(endpointkit.AUTO, kind)


reg = endpointkit.registry = _AutoRegistry()
reg.policy, reg.recent = {}, {}
endpointkit.AUTO = "auto"

# The fakes are this device: the Shell registers no real provider beside them.
connections.register = lambda registry=None: []
fake.bench(endpointkit.registry, delay=1)

la = L.Launcher(App.current() or App())
la.scan(_join(_ROOT, "apps"))
# Give Audio a second page even when the installed apps fill just one.
la.info["tone"] = {"title": "Tone", "category": "Audio", "icon": "speaker"}
la.home = "home"

import apps.home as home  # noqa: E402
import apps.settings as settings  # noqa: E402

# -- plants: each must make a check fail -------------------------------------


def _plant_tall_tabs():
    # The tabs keep their old 56 px, whatever the bar's height.
    home.tab_height = lambda scope: 56


def _plant_home_word():
    # The bar says "Home" in words on the home screen.
    Shell.home_title = lambda self: "Home"


def _plant_name_not_saved():
    # Save says it saved, and doesn't.
    settings.device.save_name = lambda text: "Saved"


def _plant_clock_unsaved():
    # The switch moves, and the clock stays 12-hour.
    settings.device.clock = type("clock", (), {"hour24": staticmethod(lambda: False),
                                           "set_hour24": staticmethod(lambda on: None)})


def _plant_no_audio_out():
    # Sound has no Audio out card: Settings doesn't see the outputs. (Settings
    # is imported afresh each time it opens, so the plant is on the registry.)
    real = endpointkit.registry.providers
    endpointkit.registry.providers = lambda kind=None: [] if kind == "audio.out" else real(kind)


def _plant_why_unsaid():
    # The switch shows on or off, and never says whether that's the default.
    real = settings.network.power_save_state
    settings.network.power_save_state = lambda: (real()[0], "")


def _plant_no_category():
    # Home puts every app on one page.
    real = home._pages
    home._pages = lambda info, hidden=(): [("More", [t for _, tiles in real(info, hidden) for t in tiles])]


def _plant_one_line():
    # A long title is cut short on one line, as before.
    home.wrap = lambda title, font, width: title


def _plant_every_space():
    # Every space breaks the line, so a title that fits still takes two.
    home.wrap = lambda title, font, width: title.replace(" ", "\n", 1)


def _plant_small_icon():
    # The tiles keep their 24 px icons with room for more.
    home.BIG_ICON = 24


def _plant_big_everywhere():
    # A small screen's tiles take the large icon too.
    home.SMALL_ICON = 48


def _plant_one_page():
    # A tab shows what fits on one grid and drops the rest, as before pages.
    home.paged = lambda apps, per: [apps[:per]]


def _plant_dots_always():
    # A tab with one page still gets a dot under it.
    real, dot_row = home._Tab.__init__, home._dots

    def init(self, scope, page, pw, ph, apps, cols, rows, small, dots):
        real(self, scope, page, pw, ph, apps, cols, rows, small, dots)
        if not self.dots:
            self.dots = dot_row(page, 1, pw, ph - dots - 4, self.turn)

    home._Tab.__init__ = init


def _plant_no_page_swipe():
    # The pages are there, but a swipe skips them and turns the tab.
    real = home._Tab.__init__

    def init(self, *args):
        real(self, *args)
        self.strip.remove_flag(lv.obj.FLAG.SCROLLABLE)

    home._Tab.__init__ = init


def _plant_stuck_on_pages():
    # A swipe past a tab's last page goes nowhere.
    real = home._Tab.__init__

    def init(self, *args):
        real(self, *args)
        self.strip.remove_flag(lv.obj.FLAG.SCROLL_CHAIN_HOR)

    home._Tab.__init__ = init


def _plant_round_one_page():
    # A round screen's two by two grid drops what doesn't fit.
    real = home.paged
    home.paged = lambda apps, per: [apps[:per]] if per == 4 else real(apps, per)


def _plant_landscape_everywhere():
    # Every screen gets the landscape grid, whatever its shape.
    home.grid_shape = lambda w, h: (home.COLS, home.ROWS)


PLANTS = {
    "landscape_everywhere": _plant_landscape_everywhere,
    "one_line": _plant_one_line,
    "every_space": _plant_every_space,
    "small_icon": _plant_small_icon,
    "big_everywhere": _plant_big_everywhere,
    "one_page": _plant_one_page,
    "dots_always": _plant_dots_always,
    "no_page_swipe": _plant_no_page_swipe,
    "stuck_on_pages": _plant_stuck_on_pages,
    "round_one_page": _plant_round_one_page,
    "tall_tabs": _plant_tall_tabs,
    "home_word": _plant_home_word,
    "name_not_saved": _plant_name_not_saved,
    "no_category": _plant_no_category,
    "why_unsaid": _plant_why_unsaid,
    "clock_unsaved": _plant_clock_unsaved,
    "no_audio_out": _plant_no_audio_out,
}
plant = os.getenv("HOME_PLANT")
if plant:
    PLANTS[plant]()
for size, want in (((800, 480), (4, 2)), ((480, 800), (2, 4)), ((720, 720), (3, 3))):
    got = home.grid_shape(*size)
    check(got == want, "a %dx%d screen's grid is %d by %d: %r" % (size + want + (got,)))
# The launcher unloads an app when it closes, and restarts the program when
# something still holds it: these checks hold none.
del home, settings


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def coords(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return a.x1, a.y1, a.x2 - a.x1 + 1, a.y2 - a.y1 + 1


def tap(obj):
    x, y, w, h = coords(obj)
    _headless.touch(x + w // 2, y + h // 2, True, 50)
    _headless.touch(x + w // 2, y + h // 2, False, 50)


def swipe(x0, x1, y):
    """Drag a finger from (*x0*, *y*) to (*x1*, *y*), let go, and let the
    page settle."""
    step = 16 if x1 > x0 else -16
    _headless.touch(x0, y, True, 20)
    for x in range(x0, x1, step):
        _headless.touch(x, y, True, 20)
    _headless.touch(x1, y, False, 20)
    settle(1000)


def title(lbl):
    """A tile's title as its app.json gives it, without the tile's line break."""
    return lbl.get_text().replace("-\n", "-").replace("\n", " ")


def expected(category):
    """The titles Home should show on *category*'s tab, in order."""
    hidden = la.hidden()
    return [la.info[n].get("title", n) for n in sorted(la.info)
            if la.info[n].get("category", "More") == category
            and la.info[n].get("tile", True) and n not in hidden]


def paging(page):
    """*page*'s strip of grids, how many grids it has, and its dots."""
    strip = page.get_child(0)
    return strip, strip.get_child_count(), [page.get_child(i) for i in range(1, page.get_child_count())]


def page_at(strip):
    """The page *strip* shows, from 0."""
    w = coords(strip)[2]
    return (strip.get_scroll_x() + w // 2) // w


def lit(dots):
    """Which dot is lit, or None."""
    on = [i for i, d in enumerate(dots) if d.get_style_bg_color(0).to_int() == ui.ACCENT.to_int()]
    return on[0] if len(on) == 1 else None


def on_screen(obj, w=None):
    x, y, ow, oh = coords(obj)
    return 0 <= x and x + ow <= (w or SW)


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


def find(obj, text):
    for c in walk(obj, lv.label_class):
        if c.get_text() == text:
            return c
    return None


def wait_for(name, previous=None):
    # The launcher switches from a timer on the real clock: wait for it, up to 3 s.
    for _ in range(60):
        if la.current == name and la.scope is not previous:
            break
        time.sleep(0.05)
        settle(40)
    settle()


def shot(name):
    if SHOTS:
        _headless.refresh()
        _headless.save_raw(_join(SHOTS, name + ".raw"), SW, SH)


def app_json(name):
    with open(_join(_ROOT, "apps", name, "app.json")) as f:
        return json.load(f)


restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart

shell = touch.TouchShell(la)
la.shell = shell
bar = shell.bar
la.boot("home")
settle()
scope = la.scope
shot("home")

# -- the tabs -------------------------------------------------------------------

tv = walk(scope.root, lv.tabview_class)
tv = tv[0] if tv else None
check(tv is not None, "Home is a tab view")
tabs = tv.get_tab_bar() if tv is not None else None
names = [c.get_child(0).get_text() if c.get_child_count() else "" for c in walk(tabs, lv.button_class)] if tabs else []
check(names[:6] == ["Audio", "Desk", "Games", "Link", "System", "Video"] or names == ["Audio", "Desk", "Games", "Link", "System", "Video"],
      "a tab per category, in order, System and Games among them: %r" % (names,))
if tabs is not None:
    x, y, w, h = coords(tabs)
    check(h == bar.height and y + h == SH, "the tabs are as tall as the status bar, at the bottom: %r, bar %d" % ((y, h), bar.height))
    for c in walk(tabs, lv.label_class):
        lx, ly, lw, lh = coords(c)
        if not (y <= ly and ly + lh <= y + h):
            check(False, "a tab's label is inside its tab: %r in %r" % ((ly, lh), (y, h)))
            break
    # Neighbouring labels clear each other, so no two tabs read as one word.
    spans = sorted((coords(c)[0], coords(c)[0] + coords(c)[2]) for c in walk(tabs, lv.label_class))
    for (_, right), (left, _) in zip(spans, spans[1:]):
        if left - right < 4:
            check(False, "tab labels keep 4 px apart: %r" % (spans,))
            break


def page_of(category):
    """The titles on *category*'s page, from the tiles Home made."""
    if tv is None or category not in names:
        return []
    page = tv.get_content().get_child(names.index(category))
    return [t for t in texts(page)]


def tiles_of(category):
    """``[(button, icon, label), ...]`` for *category*'s tiles."""
    if tv is None or category not in names:
        return []
    page = tv.get_content().get_child(names.index(category))
    out = []
    for b in walk(page, lv.button_class):
        imgs, lbls = walk(b, lv.image_class), walk(b, lv.label_class)
        if imgs and lbls:
            out.append((b, imgs[0], lbls[0]))
    return out


def inside(inner, outer):
    x, y, w, h = coords(inner)
    ox, oy, ow, oh = coords(outer)
    return ox <= x and oy <= y and x + w <= ox + ow and y + h <= oy + oh


# -- the tiles: titles on two lines, larger icons ---------------------------------

audio = {lbl.get_text(): (b, img, lbl) for b, img, lbl in tiles_of("Audio")}
check("MIDI\nController" in audio,
      "a title too long for its tile breaks at its space onto a second line: %r" % (sorted(audio),))
check(all(title in audio for title in ("Now Playing", "Spotify", "Media Player")),
      "a title that fits stays on one line: %r" % (sorted(audio),))
for b, img, lbl in [t for c in names for t in tiles_of(c)]:
    lines = lbl.get_text().count("\n") + 1
    font_h = lbl.get_style_text_font(0).line_height
    if lines > 2 or coords(lbl)[3] > 2 * font_h:
        check(False, "no title takes more than two lines: %r" % (lbl.get_text(),))
        break
    if not inside(lbl, b) or not inside(img, b):
        check(False, "each tile's icon and title are inside it: %r" % (lbl.get_text(),))
        break
    if coords(img)[1] + coords(img)[3] > coords(lbl)[1]:
        check(False, "each icon is above its title: %r" % (lbl.get_text(),))
        break
sizes = sorted(set(coords(img)[2] for _, img, _ in tiles_of("Audio")))
check(sizes == [48], "the tiles at 480x320 have 48 px icons: %r" % (sizes,))
row = [coords(img)[1] for _, img, _ in tiles_of("Audio")[:4]]
check(len(set(row)) == 1, "the icons in a row line up, whatever their titles: %r" % (row,))

# -- pages within a tab ---------------------------------------------------------


def _pages_hold_everything(tv, names, per, where):
    for category in names:
        page = tv.get_content().get_child(names.index(category))
        strip, count, dots = paging(page)
        want = expected(category)
        got = [title(lbl) for _, _, lbl in tiles_of_page(page)]
        # A title cut short with dots counts as the title it starts.
        same = len(got) == len(want) and all(g == w or (g.endswith("...") and w.startswith(g[:-3])) for g, w in zip(got, want))
        check(same, "%s: every app on %s's tab is on one of its pages, in order: %r, want %r" % (where, category, got, want))
        n = (len(want) + per - 1) // per or 1
        check(count == n, "%s: %s has ceil(%d/%d) = %d pages: %d" % (where, category, len(want), per, n, count))
        check(len(dots) == (n if n > 1 else 0), "%s: %s has a dot per page only with more than one page: %d dots, %d pages" % (where, category, len(dots), n))


def tiles_of_page(page):
    out = []
    for b in walk(page, lv.button_class):
        imgs, lbls = walk(b, lv.image_class), walk(b, lv.label_class)
        if imgs and lbls:
            out.append((b, imgs[0], lbls[0]))
    return out


if tv is not None:
    _pages_hold_everything(tv, names, 8, "480x320")
    check(len(expected("Audio")) > 8, "the Audio tab has more apps than one grid holds: %d" % len(expected("Audio")))
    tiles = {title(lbl): b for b, _, lbl in tiles_of("Audio")}
    # Which apps spill onto the second page depends on what this interpreter can run.
    spill = expected("Audio")[8:]
    check(all(t in tiles for t in spill), "the apps past the first eight are on the Audio tab: %r, %r" % (spill, sorted(tiles)))
    strip, count, dots = paging(tv.get_content().get_child(0))
    y = coords(strip)[1] + coords(strip)[3] // 2
    check(tv.get_tab_active() == 0 and page_at(strip) == 0 and lit(dots) == 0, "Home opens on Audio's first page, its first dot lit")
    check(not on_screen(tiles.get(spill[0], strip)) or plant == "one_page", "%s waits on the second page" % spill[0])
    shot("audio_page1")
    swipe(SW - 60, 60, y)
    check(tv.get_tab_active() == 0 and page_at(strip) == 1, "a swipe left turns Audio to its second page: tab %d, page %d" % (tv.get_tab_active(), page_at(strip)))
    check(all(t in tiles and on_screen(tiles[t]) for t in spill), "where %s show" % " and ".join(spill))
    check(lit(dots) == 1, "and the second dot is lit: %r" % (lit(dots),))
    shot("audio_page2")
    swipe(SW - 60, 60, y)
    check(tv.get_tab_active() == 1, "past the last page, a swipe left moves to the Desk tab: %d" % tv.get_tab_active())
    desk_strip = paging(tv.get_content().get_child(1))[0]
    check(page_at(desk_strip) == 0, "on its first page")
    swipe(60, SW - 60, y)
    check(tv.get_tab_active() == 0 and page_at(strip) == count - 1, "a swipe right comes back to Audio's last page: tab %d, page %d" % (tv.get_tab_active(), page_at(strip)))
    swipe(60, SW - 60, y)
    check(tv.get_tab_active() == 0 and page_at(strip) == 0 and lit(dots) == 0, "and another to its first: tab %d, page %d" % (tv.get_tab_active(), page_at(strip)))
    if len(dots) > 1:
        tap(dots[1])
        settle(1000)
    check(page_at(strip) == 1 and lit(dots) == 1, "a tap on the second dot turns to the second page: %d" % page_at(strip))
    bar_buttons = walk(tabs, lv.button_class)
    tap(bar_buttons[1])
    settle(1000)
    tap(bar_buttons[0])
    settle(1000)
    check(tv.get_tab_active() == 0 and page_at(strip) == 0, "a tap on a tab opens it at its first page: %d" % page_at(strip))

system = page_of("System")
check(all(t in system for t in ("Info", "Settings", "Show apps")),
      "Info, Settings and Show apps are on the System page: %r" % (system,))
# Chess is there too where svgio is, which it needs.
check([n for n in page_of("Games") if n != "Chess"] == ["Gamepad", "Snake"],
      "Gamepad and Snake are on Games, with Chess at most: %r" % (page_of("Games"),))
desk = page_of("Desk")
check("Terminal" not in desk and "System" not in desk, "Desk has none of them now: %r" % (desk,))
# Terminal needs os.dupterm, which CPython lacks, so it isn't scanned here:
# its app.json says where it goes.
check(app_json("terminal").get("category") == "System", "Terminal is a System app")
for name in ("roku", "midiengine"):
    check(app_json(name).get("screen") == [800, 480], "%s needs an 800 x 480 screen" % name)
    check((name in la.info) == (SW >= 800 and SH >= 480), "%s is listed only where it fits" % name)
check(not any(e.get("gear") for e in la.info.values()), "no app asks for a gear button")
check("system" not in la.info and L.current_name("system") == "info" and "Info" not in desk,
      "System is renamed to Info and gone from the apps folder, off Desk: %r" % (la.info.get("system"),))

# -- the bar on the home screen ---------------------------------------------------

check(bar.title.get_text() == "" and bar.title_icon is not None, "Home's title on the bar is the Home icon: %r" % (bar.title.get_text(),))
check(bar.header.get_child_count() == (2 if bar.title_icon is not None else 1),
      "and Home puts nothing else on the bar, no System or hidden-apps button: %d" % bar.header.get_child_count())
check(not walk(bar.header, lv.button_class), "no button in the bar's header on the home screen")

# -- Settings: the board's name ----------------------------------------------------

before = boarddev.name()
# Home's objects go with it: hold none past the switch.
del scope, tv, tabs, c
la.switch("settings")
settle()
check(la.current == "settings", "Settings opens: %r" % (la.current,))
listed = [t for t in texts(la.scope.root) if t in ("Device", "Network", "Bluetooth", "Sound", "Storage", "USB", "Assistants", "Link")]
check(listed == ["Device", "Network", "Sound", "Link"], "a narrow screen opens on the list of the pages it has: %r" % (listed,))
shot("settings_pages")


def settings_page(title):
    """Open Settings' page *title* from its list."""
    got = find(la.scope.root, title)
    if got is not None:
        tap(got.get_parent())
        settle()


settings_page("Device")
fields = walk(la.scope.root, lv.textarea_class)
field = fields[0] if fields else None
check(field is not None and field.get_text() == before, "Device name shows the board's name: %r" % (field and field.get_text(),))
save = find(la.scope.root, "Save")
check(save is not None, "with a Save button")
shot("settings")
if field is not None and save is not None:
    field.set_text("kitchen-zero")
    tap(save.get_parent())
    settle()
    check(boarddev.name() == "kitchen-zero", "Save gives the board the name: %r" % (boarddev.name(),))
    check(any(t.startswith("Saved") for t in texts(la.scope.root)), "and says so")
    field.set_text("-kitchen")
    tap(save.get_parent())
    settle()
    check(boarddev.name() == "kitchen-zero", "a name the board can't take isn't saved: %r" % (boarddev.name(),))
    check(any("hyphen" in t for t in texts(la.scope.root)), "and Settings says why: %r" % (texts(la.scope.root),))
    field.set_text("")
    tap(save.get_parent())
    settle()
    check(boarddev.name() == before, "an empty name goes back to the default: %r" % (boarddev.name(),))
    check(field.get_text() == before, "and the field shows it: %r" % (field.get_text(),))

# The Clock card switches the bar between 12-hour, the default, and 24-hour.
from applibs.app import clock  # noqa: E402

clock_card = find(la.scope.root, "Clock")
clock_switch = None
if clock_card is not None:
    found = walk(clock_card.get_parent(), lv.switch_class)
    clock_switch = found[0] if found else None
check(clock_switch is not None and not clock.hour24(), "Device has a Clock card, 12-hour by default: %r" % (texts(la.scope.root),))
if clock_switch is not None:
    # Below the Look card on a small screen: scroll to it, as a finger would.
    clock_switch.scroll_to_view_recursive(False)
    settle()
    tap(clock_switch)
    settle()
    on = clock.hour24()
    clock._hour24 = None  # read it back from settings.json, as the next start does
    check(on and clock.hour24(), "its switch makes the clock 24-hour, kept for the next start")
    tap(clock_switch)
    settle()
    check(not clock.hour24(), "and back to 12-hour")
    # And back up to the page's top, where its back button is.
    up = clock_switch.get_parent()
    while up is not None:
        up.scroll_to_y(0, False)
        up = up.get_parent()
    settle()

# Wi-Fi power saving, on every screen size.
back = [b for b in walk(la.scope.root, lv.button_class) if b.get_child_count() == 1 and b.get_child(0).check_type(lv.image_class)]
if back:
    tap(back[0])
    settle()
check(find(la.scope.root, "Network") is not None and not walk(la.scope.root, lv.textarea_class),
      "back goes to the list: %r" % (texts(la.scope.root),))
settings_page("Network")
switches = walk(la.scope.root, lv.switch_class)
sw = switches[0] if switches else None
check(sw is not None and find(la.scope.root, "Wi-Fi power saving") is not None, "Settings has the Wi-Fi power saving switch")


def said():
    return [t for t in texts(la.scope.root) if t.startswith(("On ", "Off ", "Set by"))]


def flip(on):
    if on:
        sw.add_state(lv.STATE.CHECKED)
    else:
        sw.remove_state(lv.STATE.CHECKED)
    sw.send_event(lv.EVENT.VALUE_CHANGED, None)
    settle()


if sw is not None:
    check(not sw.has_state(lv.STATE.CHECKED) and said() == ["Off by default: no battery is fitted."],
          "with no battery it's off, and says that's the default: %r" % (said(),))
    flip(True)
    check(wm.chosen is True and said() == ["Set by you."], "turning it on is remembered, as set by you: %r %r" % (wm.chosen, said()))
    default = find(la.scope.root, "Default")
    if default is not None:
        tap(default.get_parent())
        settle()
    check(wm.chosen is None and not sw.has_state(lv.STATE.CHECKED), "Default forgets the choice: %r" % (wm.chosen,))
    wm.bluetooth = True
    la.switch("settings")
    settle()
    settings_page("Network")
    sw = walk(la.scope.root, lv.switch_class)[0]
    check(sw.has_state(lv.STATE.CHECKED) and said() == ["On by default: Bluetooth is running."],
          "while Bluetooth runs it's on, by default: %r" % (said(),))
    wm.bluetooth = False
    wm.battery = True
    la.switch("settings")
    settle()
    settings_page("Network")
    sw = walk(la.scope.root, lv.switch_class)[0]
    check(sw.has_state(lv.STATE.CHECKED) and said() == ["On by default: a battery is fitted."],
          "with a battery it's on, by default: %r" % (said(),))
    del sw

# The networks are joined from Settings now: its card opens the picker at them.
check(find(la.scope.root, "Networks") is not None, "the Network page has the networks' card")
kind_row = [t for t in walk(la.scope.root, lv.label_class) if t.get_text() == "Network" and t.get_parent().get_parent().check_type(lv.button_class)]
check(len(kind_row) == 1, "with a row for the network kind")
shot("settings_network")
if kind_row:
    tap(kind_row[0].get_parent())
    settle()
    picker = shell.picker
    check(picker is not None and picker.is_open() and picker.kind == "net", "the row opens the picker at the networks")
    if picker is not None:
        shot("settings_networks_picker")
        tap(picker.back)
        settle()
        check(not picker.is_open() and la.current == "settings", "and back closes it, back on Settings")
    del picker
del kind_row

# The synth is a service, and its own card is on the page its service names.
# Another app can open Settings at a page. Here it opens at Sound.
la.switch("home")
settle()
la.scope.switch("settings", at="Sound")
multimer.sleep_ms(20)  # the request is a launcher timer
settle()
settings_app = sys.modules.get("apps.settings")
check(la.current == "settings" and settings_app is not None and settings_app.view is not None and settings_app.view.page == "Sound",
      "an app opens Settings at a page: %r" % (settings_app.view and settings_app.view.page,))
check(find(la.scope.root, "Board synth") is not None and find(la.scope.root, "SoundFont") is not None,
      "the Sound page has the synth's card: %r" % (texts(la.scope.root),))
said = texts(la.scope.root)
check("Audio out" in said and "Synth" in said and said.index("Audio out") < said.index("Synth"),
      "and Audio out, at the top: %r" % (said,))
sound_auto = find(la.scope.root, "Use new sound devices automatically")
check(sound_auto is not None, "Sound has a switch for automatic devices")
shot("settings_sound")
if sound_auto is not None:
    switch = sound_auto.get_parent().get_child(1)
    check(switch.has_state(lv.STATE.CHECKED), "Sound starts with both automatic choices on")
    tap(switch)
    check(not reg.auto("audio.out") and not reg.auto("audio.in"), "Sound switches both directions off")
    tap(switch)
    check(reg.auto("audio.out") and reg.auto("audio.in"), "Sound switches both directions back on")
check(bar.title.get_text() == "Settings" and bar.title_icon is None, "an app's title is words again: %r" % (bar.title.get_text(),))

reg.auto = None
settings_app.view.open("Sound")
check(find(la.scope.root, "Use new sound devices automatically") is None, "Sound omits the switch without registry.auto")
del reg.auto
from apps.settings import inputdevices, pages  # noqa: E402

check(not pages.cards("USB"), "automatic input settings do not add the USB page to a desktop")

# The desktop render can stand in for a board without opening any host ports.
real_register, real_sys = connections.register, inputdevices.sys


class _InputPlatform:
    platform = "emscripten"


connections.register = lambda registry=None: ["midiports"]
check(not pages.cards("Input devices"), "desktop MIDI does not add an Input devices page")
inputdevices.sys = _InputPlatform
check(not pages.cards("Input devices"), "browser MIDI does not add an Input devices page")

_InputPlatform.platform = "esp32"
connections.register = real_register
check(not pages.cards("Input devices"), "a board without input providers leaves out Input devices")
for provider in ("usb.host", "bthid", "midiports"):
    connections.register = lambda registry=None: [provider]
    check(bool(pages.cards("Input devices")), "a board with %s has Input devices" % provider)
reg.auto = None
check(not pages.cards("Input devices"), "a registry without auto leaves out Input devices")
del reg.auto

connections.register = lambda registry=None: ["usb.host"]
check(not pages.cards("USB"), "a USB host does not add the board's USB device page")
pages.on_look()
settings_app.view.back()
settle()
settings_page("Input devices")
check(settings_app.view.page == "Input devices", "Input devices opens from the Settings list")
shot("settings_input_devices")
for label, kinds in (
    ("Use new gamepads", ("gamepad",)),
    ("Use new keyboards and mice", ("keys", "pointer")),
    ("Use new MIDI devices", ("midi.in",)),
):
    said = find(la.scope.root, label)
    check(said is not None, "Input devices has a switch labelled " + label)
    if said is not None:
        tap(said.get_parent().get_child(1))
        check(all(not reg.auto(kind) for kind in kinds), label + " changes every kind in the row")

connections.register, inputdevices.sys = real_register, real_sys
del inputdevices, pages

del settings_app
la.switch("home")
settle()
top = lv.layer_top()
previous = {kind: reg.chosen(kind) for kind in ("audio.out", "audio.in")}
for kind, name in (("audio.out", "pnpout"), ("audio.in", "pnpin")):
    reg.register(fake.FakeProvider(kind, name, [("headset", "KM-K4")]))
    endpoint_id = name + ":headset"
    reg.find(endpoint_id).device = "usb:headset"
    reg.arrived(kind, endpoint_id)
settle()
said, undo = find(top, "Sound now on KM-K4"), find(top, "Undo")
check(said is not None and undo is not None, "Home shows a named toast with Undo for a USB headset")
shot("home_sound_undo")
if undo is not None:
    tap(undo.get_parent())
    check(all(reg.chosen(kind) == ids for kind, ids in previous.items()), "Undo restores both previous sound choices")
    check(said.get_parent().has_flag(lv.obj.FLAG.HIDDEN), "Undo dismisses the toast")
reg.arrived("audio.out", "pnpout:headset")
_headless.advance(6000)
settle()
if said is not None:
    check(said.get_parent().has_flag(lv.obj.FLAG.HIDDEN), "the toast expires")
for kind, ids in previous.items():
    reg.select(kind, ids)

# -- Show apps and Info open --------------------------------------------------------

la.switch("showapps")
settle()
check(la.current == "showapps" and "Always shown" in texts(la.scope.root), "Show apps opens, with the apps it always shows")
shot("showapps")
# Unix MicroPython's sockets have no getsockname, which Info's network row reads.
if sys.implementation.name != "micropython":
    la.switch("info")
    settle()
    check(la.current == "info" and bar.title.get_text() == "Info", "Info opens, titled Info: %r" % (bar.title.get_text(),))
la.switch("home")
settle()

# The desktop display stands in for a board with an unfinished setup step.
from applibs import app as appkit, setup  # noqa: E402
real_host = appkit.host
appkit.host = lambda: "board"
setup.pending = lambda: False
la.switch("home")
settle()
offer = "Set up %s?" % boarddev.name()
check(find(la.scope.root, offer) is None, "completed setup leaves Home clear")
setup.pending = lambda: True
la.switch("home")
settle()
root = la.scope.root
offer_title, start, dismiss = (find(root, s) for s in (offer, "Start", "Not now"))
check(offer_title and start and dismiss, "Home offers unfinished Setup above its tiles")
if offer_title and start and dismiss:
    check(coords(dismiss)[1] < coords(walk(root, lv.tabview_class)[0])[1], "Setup actions are above the launcher")
    shot("home_setup_offer")
    tap(start.get_parent())
    wait_for("setup")
    check(la.current == "setup", "Start opens Setup")
    la.switch("home")
    settle()
    previous = la.scope
    tap(find(previous.root, "Not now").get_parent())
    wait_for("home", previous)
    check(find(la.scope.root, offer) is None, "Not now removes the offer")
    check("setup" in la.names and "setup" not in la.hidden(), "Setup remains in the app list")
appkit.host = real_host
check(restarts == [], "nothing restarted: %r" % (restarts,))
la.stop()

import apps.info  # noqa: E402

check(not hasattr(apps.info, "_power_save_switch"), "Info has no power saving switch: Settings has the one")

# -- a smaller screen's tiles ----------------------------------------------------------

# The launcher unloaded Home when it stopped: this import is a fresh copy,
# so a plant on the tiles goes in again.
import apps.home as home  # noqa: E402

if plant in ("one_line", "every_space", "small_icon", "big_everywhere"):
    PLANTS[plant]()
# A 320x240 card's stacked small-tile layout (4x2 of 68x87), when Home keeps four columns.
small_page = lv.obj(lv.screen_active())
small_page.set_size(320, 240)


class _Scope:
    launcher = la

    def switch(self, name):
        pass


home._grid(_Scope(), small_page, 304, 192, sorted(t for _, ts in home._pages(la.info) for t in ts)[:8])
sizes = sorted(set(coords(img)[2] for img in walk(small_page, lv.image_class)))
check(sizes == [24], "a smaller screen's tiles keep 24 px icons: %r" % (sizes,))
check(home.wrap("Walkie-talkie", lv.font_montserrat_14, 60) == "Walkie-\ntalkie",
      "a hyphen is a place to break, and stays on the first line: %r" % (home.wrap("Walkie-talkie", lv.font_montserrat_14, 60),))
check(home.wrap("Supercalifragilistic", lv.font_montserrat_14, 60) == "Supercalifragilistic",
      "a single word too long for the tile isn't broken: it's cut short")
small_page.delete()

# -- a round screen pages too ----------------------------------------------------------

if plant in ("one_page", "round_one_page"):
    PLANTS[plant]()
RW = 240


class _Round:
    display_drv = type("drv", (), {"round": True})()


sys.modules["board_config"] = _Round()
# The first screen goes on drawing into its frame: keep that alive.
first_frame = _headless._state["frame"]
_headless.display(RW, RW)
_headless.pointer().set_display(lv.display_get_default())
from applibs.app.shell import is_round  # noqa: E402

check(is_round(), "the second screen is round")


class _RoundScope(_Scope):
    root = lv.screen_active()
    size = (RW, RW)
    rect = (0, 0, RW, RW)
    header = None
    bar = None
    kept = {}

    def store(self):
        return self.kept


home.main(_RoundScope())
settle()
rtv = walk(lv.screen_active(), lv.tabview_class)[0]
rnames = [c.get_child(0).get_text() for c in walk(rtv.get_tab_bar(), lv.button_class)]
_pages_hold_everything(rtv, rnames, 4, "round")
rstrip, rcount, rdots = paging(rtv.get_content().get_child(0))
y = coords(rstrip)[1] + coords(rstrip)[3] // 2
x0, _, rw, _ = coords(rstrip)
if SHOTS:
    _headless.refresh()
    _headless.save_raw(_join(SHOTS, "round_page1.raw"), RW, RW)
swipe(x0 + rw - 20, x0 + 20, y)
check(rtv.get_tab_active() == 0 and page_at(rstrip) == 1 and lit(rdots) == 1,
      "on a round screen a swipe turns Audio's page too: tab %d, page %d" % (rtv.get_tab_active(), page_at(rstrip)))
if SHOTS:
    _headless.refresh()
    _headless.save_raw(_join(SHOTS, "round_page2.raw"), RW, RW)

print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
