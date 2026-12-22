# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Files app on real LVGL with no window, driven by a finger.

Two folders stand in for a board's flash and its SD card. A finger taps
through them: into a folder and back, a file's actions, Open, Rename,
Delete with its question, Info and New folder. A stand-in "Cast to" takes
pictures and songs, as a device's own action would through `applibs.app.fileactions`.

    python tests/appkit/files_contract.py
    micropython -X heapsize=16M tests/appkit/files_contract.py
    python tests/appkit/files_contract.py --plant=no-ask     # must FAIL
    python tests/appkit/files_contract.py --shots=DIR        # save the screens checked

It prints one PASS/FAIL line per check and exits 1 on any failure, 2 if
something it needs isn't there. ``--plant=NAME`` breaks Files in one known
way first (see ``PLANTS``), and the check that guards against it must fail.
``--shots=DIR`` saves the list, a file's actions and the Delete question as
``DIR/<name>.raw`` (a ``W H`` line, then RGB565).
"""

import json
import os
import sys
import time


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
_PATHS = [_join(_ROOT, "lib"), _HERE, _TESTS, _ROOT, _join(_OMNI, "packages", "endpointkit"), _LIB]
if sys.implementation.name != "micropython":
    _PATHS.insert(4, _join(_OMNI, "packages", "icons"))
    _PATHS.append(_join(_OMNI, "utils"))  # ttfio over freetype-py
sys.path[:0] = _PATHS


class _Module:
    pass


sys.modules["board_config"] = _Module()
sys.modules["board_peripherals"] = _Module()

try:
    import icons  # noqa: F401
    import lvgl as lv
except ImportError as e:
    print("can't run the Files checks:", e)
    sys.exit(2)

import _headless  # noqa: E402

W, H = 480, 320
_headless.display(W, H)
_headless.pointer()

import apps.files as files  # noqa: E402
from apps.files import browse  # noqa: E402
from applibs.app import clock, fileactions, places  # noqa: E402
from applibs.app import openwith  # noqa: E402

SHOTS = None
_n = [0]


def _tmp():
    base = os.getenv("TMPDIR") or "/tmp"
    _n[0] += 1
    path = "%s/files-contract-%d-%d" % (base, int(time.time() * 1000) % 1000000000, _n[0])
    os.mkdir(path)
    return path


def _put(path, data=b"x"):
    with open(path, "wb") as f:
        f.write(data)


def _rmtree(path):
    if browse.is_dir(path):
        for name in os.listdir(path):
            _rmtree(path + "/" + name)
        os.rmdir(path)
    else:
        os.remove(path)


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


# -- the pretend board -----------------------------------------------------------


class Launcher:
    def __init__(self):
        with open(_join(_ROOT, "apps", "mediaplayer", "app.json")) as manifest:
            media_player = json.load(manifest)
        with open(_join(_ROOT, "apps", "photos", "app.json")) as manifest:
            photos = json.load(manifest)
        self.info = {
            "mediaplayer": media_player,
            "photos": photos,
            "files": {"title": "Files", "opens": [".txt"]},  # never offered itself
            "viewer": {"title": "Viewer", "opens": [".txt"]},
            "editor": {"title": "Editor", "opens": [".TXT"]},
            "hidden": {"title": "Not here", "opens": [".wav"]},  # its info, but not registered
        }
        self.names = ("mediaplayer", "photos", "files", "viewer", "editor")
        self.shell = Shell()


class Shell:
    home_button = None  # a check puts one in the corner


class Scope:
    def __init__(self):
        self.root = lv.obj(lv.screen_active())
        self.root.set_size(W, H)
        self.root.set_style_pad_all(0, 0)
        self.size = (W, H)
        self.name = "files"
        self.launcher = Launcher()
        self.closers = []
        self.switched = []
        self.pending = []

    def on_close(self, fn):
        self.closers.append(fn)

    def after(self, ms, fn):
        self.pending.append(fn)

    def switch(self, name, at=None):
        self.switched.append((name, at))

    def close(self):
        for fn in self.closers:
            fn()
        self.closers = []
        self.root.delete()


class Board:
    """Two places, and a record of what Files asked `places.hold` for."""

    def __init__(self):
        self.flash = _tmp()
        self.card = _tmp()
        self.holds = []
        os.mkdir(self.flash + "/music")
        _put(self.flash + "/music/b song.mp3", b"y" * 2048)
        _put(self.flash + "/music/A song.mp3", b"y" * 10)
        os.mkdir(self.flash + "/lib")
        _put(self.flash + "/boot.py", b"print(1)\n")
        _put(self.flash + "/notes.txt", b"hello\n")
        os.mkdir(self.card + "/photos")
        _put(self.card + "/photos/cat.jpg", b"\xff\xd8" * 100)
        browse.roots = lambda: [browse.Place("Flash", self.flash), browse.Place("SD card", self.card, True)]
        places.hold = lambda owner, write=False, on_remount=None: self.holds.append(write) or (False, False)

    def gone(self):
        _rmtree(self.flash)
        _rmtree(self.card)


cast = []
# Registered before Files opens, as a service's is: a TV takes pictures and songs.
fileactions.register("Cast to", lambda path: path.endswith(".jpg") or path.endswith(".mp3"), lambda scope, path: cast.append(path))

# -- the finger ------------------------------------------------------------------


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
    """The button whose label says *text*."""
    kinds = (lv.button_class, lv.list_button_class, lv.msgbox_footer_button_class)
    for c in walk(obj, lv.label_class):
        if c.get_text() == text:
            p = c.get_parent()
            while p is not None and not any(p.check_type(k) for k in kinds):
                p = p.get_parent()
            if p is not None:
                return p
    raise AssertionError("no %r on the screen: %r" % (text, texts(obj)))


def _settle():
    for _ in range(3):
        _headless.advance(30)


def tap(obj, ms=60):
    """A finger on *obj*'s middle for *ms*, then off."""
    obj.scroll_to_view_recursive(False)
    _settle()
    a = lv.area_t()
    obj.get_coords(a)
    x, y = (a.x1 + a.x2) // 2, (a.y1 + a.y2) // 2
    _headless.touch(x, y, True, 30)
    _headless.touch(x, y, True, ms)
    _headless.touch(x, y, False, 30)
    _settle()


def hold(obj):
    tap(obj, 900)


def rows(view):
    """Each row's name, top to bottom."""
    out = []
    for b in walk(view.list, lv.list_button_class):
        t = texts(b)
        out.append(t[0] if t else "")
    return out


def sheet(view):
    """The labels on the sheet or question that's open, or None."""
    return texts(view.asking) if view.asking is not None else None


def shoot(name):
    if SHOTS is not None:
        _headless.refresh()
        _headless.save_raw("%s/%s.raw" % (SHOTS, name), W, H)


def opened():
    board = Board()
    scope = Scope()
    files.main(scope)
    _settle()
    return board, scope, files.state


def closed(board, scope):
    scope.close()
    board.gone()


TESTS = []


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the checks ------------------------------------------------------------------


@check
def the_places_come_first_and_the_card_is_mounted_read_only():
    board, scope, v = opened()
    try:
        expect(rows(v) == ["Flash", "SD card"], "places: %r" % (rows(v),))
        expect(board.holds == [False], "holds at open: %r" % (board.holds,))
    finally:
        closed(board, scope)


@check
def get_card_asks_the_selected_device():
    from applibs.bt import btfiles, btsend

    board, scope, v = opened()
    available, devices, pull = btsend.available, btsend.devices, btfiles.pull_card
    asked = []
    drawn = []
    waiting = "Asking Phone for a card..."

    def receive(addr):
        expect(drawn, "the phone was asked before the waiting note drew")
        asked.append(addr)
        return "/received/contact.vcf"

    try:
        btsend.available = lambda: True
        btsend.devices = lambda: [(b"123456", "Laptop"), (b"654321", "Phone")]
        btfiles.pull_card = receive
        v.show(None)
        _settle()
        tap(find(v.list, "Get contact card"))
        # Send the same click without advancing LVGL's clock to its next draw.
        find(scope.root, "Phone").send_event(lv.EVENT.CLICKED, None)
        expect(not asked and len(scope.pending) == 1, "the pull did not wait for the next turn")
        notes = [lbl for lbl in walk(scope.root, lv.label_class) if lbl.get_text() == waiting]
        expect(len(notes) == 1, "the waiting note is missing")
        notes[0].add_event_cb(lambda e: drawn.append(True), lv.EVENT.DRAW_MAIN_END, None)
        scope.pending.pop()(None)
        expect(asked == [b"654321"] and "Saved /received/contact.vcf" in texts(scope.root))
        tap(find(scope.root, "OK"))
    finally:
        btsend.available, btsend.devices, btfiles.pull_card = available, devices, pull
        closed(board, scope)


@check
def a_folder_lists_folders_then_files_and_back_goes_up():
    board, scope, v = opened()
    try:
        tap(find(v.list, "Flash"))
        expect(rows(v) == ["lib", "music", "boot.py", "notes.txt"], "flash: %r" % (rows(v),))
        tap(find(v.list, "music"))
        expect(rows(v) == ["A song.mp3", "b song.mp3"], "music: %r" % (rows(v),))
        expect("2.0 KB" in texts(v.list), "sizes: %r" % (texts(v.list),))
        shoot("files-list")
        tap(v.back)
        expect(v.folder == board.flash, "back went to %r" % (v.folder,))
        tap(v.back)
        expect(v.folder is None and rows(v) == ["Flash", "SD card"], "back again: %r" % (rows(v),))
    finally:
        closed(board, scope)


@check
def a_file_offers_open_first_and_files_own_last():
    board, scope, v = opened()
    try:
        v.show(board.flash + "/music")
        _settle()
        tap(find(v.list, "A song.mp3"))
        got = sheet(v)
        expect(got == ["A song.mp3", "Open", "Cast to", "Rename", "Delete", "Info", "Cancel"], "song: %r" % (got,))
        shoot("files-actions")
        tap(find(v.asking, "Cancel"))
        v.show(board.card + "/photos")
        _settle()
        tap(find(v.list, "cat.jpg"))
        got = sheet(v)
        expect(got == ["cat.jpg", "Open", "Cast to", "Rename", "Delete", "Info", "Cancel"], "picture: %r" % (got,))
        tap(find(v.asking, "Cast to"))
        expect(cast == [board.card + "/photos/cat.jpg"], "cast: %r" % (cast,))
        v.show(board.flash)
        _settle()
        tap(find(v.list, "boot.py"))
        got = sheet(v)
        expect(got == ["boot.py", "Rename", "Delete", "Info", "Cancel"], "file without a handler: %r" % (got,))
    finally:
        del cast[:]
        closed(board, scope)


@check
def open_switches_to_the_app_at_the_file():
    board, scope, v = opened()
    try:
        v.show(board.flash + "/music")
        _settle()
        tap(find(v.list, "b song.mp3"))
        tap(find(v.asking, "Open"))
        expect(scope.switched == [("mediaplayer", board.flash + "/music/b song.mp3")], "switched: %r" % (scope.switched,))
    finally:
        closed(board, scope)


@check
def open_asks_which_when_several_apps_take_it():
    board, scope, v = opened()
    path = board.flash + "/notes.txt"
    try:
        v.show(board.flash)
        _settle()
        tap(find(v.list, "notes.txt"))
        tap(find(v.asking, "Open"))
        expect(scope.switched == [], "opened without asking: %r" % (scope.switched,))
        page = lv.layer_top()
        got = [t for t in texts(page) if t in ("Viewer", "Editor", "Files")]
        expect(got == ["Editor", "Viewer"], "the apps that open it, in order, and not Files: %r" % (texts(page),))
        tap(find(page, "Viewer"))
        expect(scope.switched == [("viewer", path)], "switched: %r" % (scope.switched,))
    finally:
        closed(board, scope)


@check
def delete_asks_first_and_cancel_keeps_it():
    board, scope, v = opened()
    path = board.card + "/photos/cat.jpg"
    try:
        v.show(board.card + "/photos")
        _settle()
        tap(find(v.list, "cat.jpg"))
        tap(find(v.asking, "Delete"))
        expect(_exists(path), "deleted without asking")
        expect(sheet(v) is not None and "Delete cat.jpg?" in sheet(v), "the question: %r" % (sheet(v),))
        shoot("files-delete")
        tap(find(v.asking, "Cancel"))
        expect(_exists(path) and v.asking is None, "Cancel deleted it, or stayed open")
        expect(board.holds == [False], "Cancel made the card writable: %r" % (board.holds,))
    finally:
        closed(board, scope)


@check
def delete_on_the_card_makes_it_writable_then_deletes():
    board, scope, v = opened()
    path = board.card + "/photos/cat.jpg"
    try:
        v.show(board.card + "/photos")
        _settle()
        tap(find(v.list, "cat.jpg"))
        tap(find(v.asking, "Delete"))
        tap(find(v.asking, "Delete"))
        expect(not _exists(path), "still there")
        expect(board.holds == [False, True], "holds: %r" % (board.holds,))
        expect(rows(v) == [], "the list: %r" % (rows(v),))
    finally:
        closed(board, scope)


@check
def a_folder_held_offers_delete_with_what_it_holds():
    board, scope, v = opened()
    try:
        v.show(board.flash)
        _settle()
        hold(find(v.list, "music"))
        expect(v.folder == board.flash, "holding went into it")
        got = sheet(v)
        expect(got == ["music", "Rename", "Delete", "Info", "Cancel"], "folder: %r" % (got,))
        tap(find(v.asking, "Delete"))
        expect(any("2 files, 0 folders" in t for t in sheet(v)), "the question: %r" % (sheet(v),))
        tap(find(v.asking, "Delete"))
        expect(not _exists(board.flash + "/music"), "the folder's still there")
        expect(board.holds == [False], "flash doesn't need the card writable: %r" % (board.holds,))
    finally:
        closed(board, scope)


@check
def rename_renames_and_refuses_a_name_taken_or_bad():
    board, scope, v = opened()
    try:
        v.show(board.flash + "/music")
        _settle()
        tap(find(v.list, "A song.mp3"))
        tap(find(v.asking, "Rename"))
        v.field.set_text("b song.mp3")
        tap(find(v.asking, "Rename"))
        expect(_exists(board.flash + "/music/A song.mp3"), "it renamed over another file")
        expect("there already" in v.status.get_text(), "status: %r" % (v.status.get_text(),))
        tap(find(v.list, "A song.mp3"))
        tap(find(v.asking, "Rename"))
        v.field.set_text("a/b")
        tap(find(v.asking, "Rename"))
        expect(_exists(board.flash + "/music/A song.mp3"), "a name with / went through")
        tap(find(v.list, "A song.mp3"))
        tap(find(v.asking, "Rename"))
        v.field.set_text("intro.mp3")
        tap(find(v.asking, "Rename"))
        expect(_exists(board.flash + "/music/intro.mp3") and not _exists(board.flash + "/music/A song.mp3"), "not renamed")
        expect(rows(v) == ["b song.mp3", "intro.mp3"], "the list: %r" % (rows(v),))
    finally:
        closed(board, scope)


@check
def new_folder_makes_one_where_you_are():
    board, scope, v = opened()
    try:
        v.show(board.card)
        _settle()
        tap(v.new)
        expect(v.field is not None, "no name asked for")
        v.field.set_text("songs")
        tap(find(v.asking, "Make"))
        expect(browse.is_dir(board.card + "/songs"), "no folder made")
        expect(rows(v) == ["photos", "songs"], "the list: %r" % (rows(v),))
        expect(board.holds == [False, True], "holds: %r" % (board.holds,))
    finally:
        closed(board, scope)


@check
def info_says_the_size_and_where():
    board, scope, v = opened()
    try:
        v.show(board.flash + "/music")
        _settle()
        tap(find(v.list, "b song.mp3"))
        tap(find(v.asking, "Info"))
        got = "\n".join(sheet(v)).split("\n")
        expect("Size: 2.0 KB" in got, "info: %r" % (got,))
        expect(any(t.startswith("Where: ") and t.endswith("/music") for t in got), "info: %r" % (got,))
        # In the zone the status bar shows: a board's clock is UTC until a library finds its zone.
        when = os.stat(board.flash + "/music/b song.mp3")[8]
        clock.set_local_time(lambda: time.localtime(time.time() + 5 * 3600))
        v.dismiss()
        tap(find(v.list, "b song.mp3"))
        tap(find(v.asking, "Info"))
        got = "\n".join(sheet(v)).split("\n")
        lt = time.localtime(when + 5 * 3600)
        changed = "Changed: %04d-%02d-%02d %02d:%02d" % lt[:5]
        expect(changed in got, "wanted %r in the zone: %r" % (changed, got))
    finally:
        clock.set_local_time(time.localtime)
        closed(board, scope)


@check
def closing_takes_files_actions_away():
    board, scope, v = opened()
    expect("Rename" in fileactions.offered(), "not registered while open")
    closed(board, scope)
    left = [a for a in fileactions.offered() if a in (files.OPEN, files.RENAME, files.DELETE, files.INFO)]
    expect(left == [], "still offered after closing: %r" % (left,))
    expect(files.state is None, "the view outlived the app")


def _overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _area(obj):
    obj.update_layout()
    a = lv.area_t()
    obj.get_coords(a)
    return (a.x1, a.y1, a.x2, a.y2)


@check
def a_corner_home_button_covers_nothing():
    # The round screen's Home button, scaled to this screen: on the diagonal near the top right.
    home = lv.button(lv.layer_top())
    home.set_size(64, 64)
    home.set_pos(W - 120, 40)
    Shell.home_button = home
    board, scope, view = opened()
    try:
        tap(find(view.list, "Flash"))  # New folder and Back show in a place
        spot = _area(home)
        first = walk(view.list, lv.list_button_class)[0]
        for name, obj in (("New folder", view.new), ("Back", view.back), ("the first row", first)):
            expect(not _overlap(_area(obj), spot), "%s is under the Home button" % name)
        tap(view.new)  # a finger on it reaches it, not Home
        expect(view.asking is not None, "tapping New folder didn't ask for a name")
        view.dismiss()
    finally:
        Shell.home_button = None
        home.delete()
        closed(board, scope)


# -- plants ----------------------------------------------------------------------


def _plant_no_ask():
    # Delete deletes at the tap.
    files.View.ask_delete = lambda self, path: (browse.delete(path), self.again())


def _plant_in_order():
    # The actions as registered: the device's before Files' Open.
    files._ordered = lambda found: found


def _plant_stays():
    # Closing leaves Files' actions on every other app's files.
    files._unregister = lambda: None


def _plant_writable():
    # The card is mounted writable from the start.
    real = files.View.__init__

    def init(self, scope):
        places.hold(scope, write=True)
        real(self, scope)

    files.View.__init__ = init


def _plant_tap_on_hold():
    # A hold on a folder also counts as a tap, and goes in.
    real = files.View._row

    def row(self, icon, text, aside, tap, hold=None):
        b = real(self, icon, text, aside, tap, hold)
        b.add_event_cb(lambda e: tap(), lv.EVENT.CLICKED, None)
        return b

    files.View._row = row


def _plant_under_home():
    # The header and list ignore a Home button in the corner.
    files.View._home_corner = lambda self: None


def _plant_utc():
    # Info shows a file's time in the board's UTC, not the zone the status bar shows.
    browse.zone = lambda: 0


def _plant_first_opener():
    # Open goes straight to the first app that takes the file, with no list.
    def first(scope, path, title=None):
        found = openwith.scope_handlers(scope, path)
        if found:
            scope.switch(found[0][0], at=path)
        return len(found)

    openwith.open = first


def _plant_pull_before_draw():
    # Run the pull on the click, before the next draw can show its note.
    Scope.after = lambda self, ms, fn: fn(None)


PLANTS = {
    "pull-before-draw": (_plant_pull_before_draw, "get_card_asks_the_selected_device"),
    "first-opener": (_plant_first_opener, "open_asks_which_when_several_apps_take_it"),
    "utc": (_plant_utc, "info_says_the_size_and_where"),
    "under-home": (_plant_under_home, "a_corner_home_button_covers_nothing"),
    "no-ask": (_plant_no_ask, "delete_asks_first_and_cancel_keeps_it"),
    "in-order": (_plant_in_order, "a_file_offers_open_first_and_files_own_last"),
    "stays": (_plant_stays, "closing_takes_files_actions_away"),
    "writable": (_plant_writable, "the_places_come_first_and_the_card_is_mounted_read_only"),
    "tap-on-hold": (_plant_tap_on_hold, "a_folder_held_offers_delete_with_what_it_holds"),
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
    global SHOTS
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            name = arg.split("=", 1)[1]
            plant, target = PLANTS[name]
            plant()
            only.append(target)
            print("PLANTED", name, "->", target)
        elif arg.startswith("--shots="):
            SHOTS = arg.split("=", 1)[1]
        else:
            only.append(arg)
    return 1 if run(only) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
