# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show apps: every app under Home's tabs, each shown or hidden with a switch,
on real LVGL with no window.

The repository's own Home runs through a real Launcher beside Nowhere
(`cant_run_app`), which shows the shared can't-run message as an app
missing its hardware does. Its "Hide from Home" button takes it off Home's
pages. Show apps, from its tile on Home's System page, lists every app under
Home's tabs in Home's order, Nowhere with its reason and its switch off.
Three apps on three tabs are hidden and Nowhere shown again in one visit,
and Home matches when it comes back. Show apps and Settings can't be hidden.
A switch whose change can't be saved goes back. Run alone, with no home
screen, Nowhere offers no Hide button.

    APPKIT_DATA=/tmp/showapps python tests/appkit/showapps_contract.py
    micropython tests/appkit/showapps_contract.py

``SHOWAPPS_SIZE=<w>x<h>`` sets the screen (800x480 by default): every row
has to fit across it, from a 240 pixel watch to a 1024 pixel panel.
``SHOWAPPS_SHOTS=<folder>`` saves Show apps and Home as raw RGB565 frames.
``SHOWAPPS_PLANT=<name>`` breaks it one way from `PLANTS`, and the checks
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
          _join(_OMNI, "packages", "icons"),
          _LIB]
if sys.implementation.name != "micropython":
    _PATHS.append(_join(_OMNI, "utils"))   # ttfio over freetype-py; a board has it built in
sys.path[:0] = _PATHS

try:
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the Show apps checks:", e)
    sys.exit(2)

import _headless  # noqa: E402

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAILED:", what)


SW, SH = (int(n) for n in (os.getenv("SHOWAPPS_SIZE") or "800x480").split("x"))
SHOTS = os.getenv("SHOWAPPS_SHOTS")
_headless.display(SW, SH)
_headless.pointer()

import time  # noqa: E402

from applibs.app import launcher as L  # noqa: E402
from applibs.app.shell import Shell  # noqa: E402
from appdev import App  # noqa: E402

la = L.Launcher(App.current() or App())
la.scan(_join(_ROOT, "apps"))


def _grab(modname, *names):
    # What these checks use from an app, without keeping the app's module:
    # the launcher counts a module still held after its app closes as a leak.
    mod = L._import(modname)
    got = [getattr(mod, n) for n in names]
    package, _, leaf = modname.rpartition(".")
    del mod
    sys.modules.pop(modname, None)
    delattr(sys.modules[package], leaf)
    return got


(home_pages,) = _grab("apps.home", "_pages")
groups, kept, ALWAYS, MAX_W = _grab("apps.showapps", "groups", "kept", "ALWAYS", "MAX_W")

# -- plants: each must make a check fail -------------------------------------

# The launcher imports Show apps afresh each time it opens, so a plant on it
# is put on each import.
_on_import = []
_import = L._import


def _import_planted(modname):
    mod = _import(modname)
    if modname == "apps.showapps":
        for plant_it in _on_import:
            plant_it(mod)
    return mod


L._import = _import_planted
_visited = [False]  # Show apps has opened


def _plant_home_ignores():
    # Home asks the launcher what's hidden; here the answer is always nothing.
    L.Launcher.hidden = lambda self: {}


def _plant_not_saved():
    L._save_hidden = lambda hidden: None


def _plant_own_order():
    def plant_it(mod):
        mod.groups = lambda info: sorted(groups(info), reverse=True)

    _on_import.append(plant_it)


def _plant_hides_anything():
    def plant_it(mod):
        mod.kept = lambda scope: set()

    _on_import.append(plant_it)


def _plant_reason_lost():
    # Hidden again from Show apps, an app forgets why it can't run.
    hide = L.Launcher.hide
    L.Launcher.hide = lambda self, name, reason="": hide(self, name, "" if _visited[0] else reason)


def _plant_wide_rows():
    def plant_it(mod):
        row = mod._row

        def wide(card, gap, title, note):
            sw = row(card, gap, title, note)
            sw.get_parent().set_width(SW + 40)
            return sw

        mod._row = wide

    _on_import.append(plant_it)


def _plant_stays_flipped():
    # A switch whose change wasn't saved keeps showing the change.
    def plant_it(mod):
        mod.OSError = KeyError

    _on_import.append(plant_it)


PLANTS = {
    "home_ignores": _plant_home_ignores,
    "not_saved": _plant_not_saved,
    "own_order": _plant_own_order,
    "hides_anything": _plant_hides_anything,
    "reason_lost": _plant_reason_lost,
    "wide_rows": _plant_wide_rows,
    "stays_flipped": _plant_stays_flipped,
}
plant = os.getenv("SHOWAPPS_PLANT")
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


def tap(obj):
    obj.scroll_to_view_recursive(False)
    settle(40)
    x, y, w, h = coords(obj)
    _headless.touch(x + w // 2, y + h // 2, True, 50)
    _headless.touch(x + w // 2, y + h // 2, False, 50)
    settle(40)


def walk(obj, cls, out=None):
    out = [] if out is None else out
    for i in range(obj.get_child_count()):
        c = obj.get_child(i)
        if c.check_type(cls):
            out.append(c)
        walk(c, cls, out)
    return out


def labels(obj):
    # A tile's title broken over two lines reads as one.
    return [(c.get_text().replace("\n", " "), c) for c in walk(obj, lv.label_class)]


def texts(obj):
    return [t for t, _ in labels(obj)]


def same(shown, text):
    # A small screen's tile cuts a long title short with dots.
    return shown == text or shown.endswith("...") and text.startswith(shown[:-3])


def find(obj, text):
    for t, lbl in labels(obj):
        if same(t, text):
            return lbl
    return None


def wait_for(name):
    # The launcher switches from a timer on the real clock: wait for it, up to 3 s.
    for _ in range(60):
        if la.current == name:
            break
        time.sleep(0.05)
        settle(40)
    settle()


def stored():
    return dict(la._hidden or {})


def shot(name):
    if SHOTS:
        _headless.refresh()
        _headless.save_raw(_join(SHOTS, "%s_%dx%d.raw" % (name, SW, SH)), SW, SH)


def rows():
    """Show apps' rows, as ``{title: (switch, [text under the title])}``,
    and its cards' headings in order."""
    out = {}
    headings = []
    for sw in walk(la.scope.root, lv.switch_class):
        row = sw.get_parent()
        said = texts(row)
        out[said[0]] = (sw, said[1:])
        heading = row.get_parent().get_child(0).get_text()
        if not headings or headings[-1] != heading:
            headings.append(heading)
    return out, headings


def on(sw):
    return sw.has_state(lv.STATE.CHECKED)


def tabs():
    """Home's tab names, in order, and the titles on its pages."""
    tv = walk(la.scope.root, lv.tabview_class)[0]
    names = [texts(b)[0] for b in walk(tv.get_tab_bar(), lv.button_class) if texts(b)]
    return names, texts(tv.get_content())


def title(name):
    return la.info[name].get("title", name)


restarts = []


def _no_restart(name, count=1):
    restarts.append(name)
    raise OSError("restarts are recorded, not done, in these checks")


L.restart_into = _no_restart

# -- Home and Nowhere ---------------------------------------------------------

la.add("nowhere", "cant_run_app")
la.info["nowhere"] = {"name": "nowhere", "title": "Nowhere", "category": "Audio", "icon": "sports_esports", "color": "#445566"}
la.home = "home"
la.shell = Shell(la)
la.boot("home")
settle()
check(stored() == {}, "nothing is hidden at first: %r" % (stored(),))
check(find(la.scope.root, "Nowhere") is not None, "Nowhere has a tile on Home")

la.switch("nowhere")
settle()
hide = find(la.scope.root, "Hide from Home")
check(hide is not None, "a can't-run screen with a home to go to offers Hide from Home: %r" % (texts(la.scope.root),))
if hide is not None:
    tap(hide.get_parent())
    wait_for("home")
check(la.current == "home", "hiding goes home: %r" % (la.current,))
check(stored() == {"nowhere": "no radio for this"}, "the hidden list keeps the reason: %r" % (stored(),))
check(find(la.scope.root, "Nowhere") is None, "Home leaves a hidden app off its pages")

# -- Show apps, from its tile --------------------------------------------------

tile = find(la.scope.root, "Show apps")
check(tile is not None, "Home has a Show apps tile")
if tile is not None:
    tap(tile.get_parent())
    wait_for("showapps")
check(la.current == "showapps", "the tile opens Show apps: %r" % (la.current,))
_visited[0] = True
listed, headings = rows()
expected = [category for category, _ in home_pages(la.info)]
check(headings == expected, "a card per tab, in Home's order: %r, Home has %r" % (headings, expected))
with_tiles = [n for n in la.info if la.info[n].get("tile", True)]
check(sorted(listed) == sorted(title(n) for n in with_tiles),
      "every app with a tile is listed once, and no other: %d rows for %d apps" % (len(listed), len(with_tiles)))
sw, under = listed.get("Nowhere", (None, []))
check(sw is not None and not on(sw) and under == ["no radio for this"],
      "Nowhere is listed, its switch off, with its reason under it: %r" % (under,))
for name in ("settings", "showapps"):
    sw, under = listed.get(title(name), (None, []))
    check(sw is not None and on(sw) and sw.has_state(lv.STATE.DISABLED) and under == [ALWAYS],
          "%s's switch is on and can't be flipped: %r" % (name, under))
check(not [t for t in texts(la.scope.root) if t.endswith("Back")], "no Back button of its own: Home goes back")

# Every row fits across the screen, its switch inside it.
for t, (sw, _) in listed.items():
    x, _, w, _ = coords(sw.get_parent())
    sx, _, swd, _ = coords(sw)
    if not (x >= 0 and x + w <= SW and sx + swd <= SW):
        check(False, "%s's row fits across the %d pixel screen: row %d+%d, switch at %d+%d" % (t, SW, x, w, sx, swd))
        break
else:
    check(True, "every row fits")
if SW > MAX_W + 80:
    x, _, w, _ = coords(next(iter(listed.values()))[0].get_parent())
    check(w <= MAX_W, "on a wide screen the rows stop at %d pixels: %d" % (MAX_W, w))
shot("showapps")

# Several at once: Nowhere back, and the first app of three tabs off.
chosen = []
for category, names in groups(la.info):
    pick = [n for n in names if n not in kept(la.scope) and n != "nowhere"]
    if pick:
        chosen.append(pick[0])
    if len(chosen) == 3:
        break
check(len(chosen) == 3, "three tabs have an app to hide: %r" % (chosen,))
tap(listed["Nowhere"][0])
check(on(listed["Nowhere"][0]) and "nowhere" not in stored(), "Nowhere's switch shows it: %r" % (stored(),))
tap(listed["Nowhere"][0])
check(stored().get("nowhere") == "no radio for this", "hidden again, it keeps its reason: %r" % (stored(),))
tap(listed["Nowhere"][0])
for name in chosen:
    tap(listed[title(name)][0])
want = {name: "" for name in chosen}
check(stored() == want, "three hidden and Nowhere shown, as flipped: %r" % (stored(),))
check(L._load_hidden() == want, "and saved for the whole device: %r" % (L._load_hidden(),))
for name in ("settings", "showapps"):
    tap(listed[title(name)][0])
check(stored() == want and on(listed[title("settings")][0]), "a tap on a kept app's switch does nothing: %r" % (stored(),))
shot("showapps_flipped")

# -- back on Home ----------------------------------------------------------------

la.switch("home")
settle()
names, shown = tabs()
want_tabs = [category for category, _ in home_pages(la.info, want)]
check(names == want_tabs, "Home's tabs are the ones left: %r, want %r" % (names, want_tabs))
check([t for t in shown if same(t, "Nowhere")] and not [n for n in chosen for t in shown if same(t, title(n))],
      "Home shows Nowhere again and leaves the three off: %r" % (shown,))
shot("home")

# Open again: the switches say what Home shows.
la.switch("showapps")
settle()
listed, _ = rows()
check(on(listed["Nowhere"][0]) and not [n for n in chosen if on(listed[title(n)][0])],
      "opened again, the switches match Home")

# A change that can't be saved puts the switch back.
save = L._save_hidden


def _full(hidden):
    raise OSError(28, "no room")


L._save_hidden = _full
sw = listed[title(chosen[0])][0]
tap(sw)
L._save_hidden = save
check(not on(sw) and stored() == want, "a show that can't be saved leaves the switch off: %r" % (stored(),))

# Put them all back.
for name in chosen:
    tap(listed[title(name)][0])
check(stored() == {}, "all shown again: %r" % (stored(),))
check(restarts == [], "nothing restarted: %r" % (restarts,))
la.stop()

# -- run alone ------------------------------------------------------------------

alone = L.Launcher(App.current() or App())
alone.add("nowhere", "cant_run_app")
alone.shell = Shell(alone)
alone.boot("nowhere")
settle()
check(find(alone.scope.root, "Hide from Home") is None, "run alone, there's no home to hide it from: no button")
alone.stop()

print("%d checks, %d failed" % (checks[0], len(failures)))
sys.exit(1 if failures else 0)
