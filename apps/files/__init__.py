# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Files: the files on the board's flash, its SD card and a USB flash drive.

The first page lists the places: Flash, then the SD card and a USB flash
drive when the board has one in. On a computer they're the OmniPython folder
in Documents, and the Music and Pictures folders apps use. Tap a place or a
folder to go in, Back to come out, and New folder to make one where you are.

Tap a file for what can be done with it. Open opens it in the app that takes
its type (an ``.mp3`` in the MP3 player); an app says which types it takes
with ``"opens"`` in its ``app.json``. Rename, Delete (asked first) and Info
(its size and when it changed) are always there, and whatever else the
device offers through `appkit.fileactions` joins them: Cast to while a TV is
there to cast to, Send over Bluetooth while Bluetooth is on. Hold a folder
for the same list.

The card and the drive are mounted read-only while Files is open, as other
apps mount them (`appkit.places.hold`), and writable only once you rename,
delete or make something there. Leaving Files lets go of them: unmounted, or
read-only again when something else still has them.
"""

import lvgl as lv

from appkit import fileactions, keys, places
from appkit.shell import is_round
from touchkit import ui

from . import browse

#: Files' own actions, registered with `appkit.fileactions` while it's open.
OPEN, RENAME, DELETE, INFO = "Open", "Rename", "Delete", "Info"
#: Where Files' own actions go among the rest: Open first, then what the
#: device offers, then these.
LAST = (RENAME, DELETE, INFO)
SHEET_W = 360  # the widest an action list gets, in pixels

state = None  # the open view, for the console and for the actions' run


def _plain(obj):
    obj.set_style_bg_opa(lv.OPA.TRANSP, 0)
    obj.set_style_border_width(0, 0)
    obj.set_style_radius(0, 0)
    obj.set_style_pad_all(0, 0)
    return obj


def _ordered(found):
    """*found*, ``[(label, run), ...]``, with Open first and Files' others last."""
    head = [a for a in found if a[0] == OPEN]
    tail = [a for label in LAST for a in found if a[0] == label]
    mid = [a for a in found if a[0] != OPEN and a[0] not in LAST]
    return head + mid + tail


class View:
    """Files' screen on *scope*: a header, the list, and the sheets over it."""

    def __init__(self, scope):
        self.scope = scope
        self.launcher = getattr(scope, "launcher", None)
        self.status = ui.status(scope)  # first: it may take a row from scope.size
        self.round = is_round()
        self.small = ui.compact(scope)
        self.places = []
        self.folder = None  # None: the list of places
        self.writing = False  # the shared mount is writable for Files
        self.asking = None  # the sheet or question open over the list
        self.field = None
        self.mounted = places.hold(scope)  # read-only until something is written
        self._build()
        self.show(None)

    # -- the screen ------------------------------------------------------------

    def _build(self):
        scope = self.scope
        W, H = scope.size
        root = scope.root
        root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        font = ui.small if self.small else ui.font
        self.font = font
        bar_h = 40 if self.small else 52
        side = W // 7 if self.round else (6 if self.small else 12)
        top = ui.CAP_BOTTOM + ui.small.line_height + 8 if self.round else (4 if self.small else 8)
        bottom = W // 8 if self.round else 0

        bar_w = W - 2 * side
        list_top = top + bar_h + 4
        home = self._home_corner()
        if home is not None and home[1] < top + bar_h and home[2] > side:
            # A Home button in the corner (on a round screen, or under the
            # compact cap) reaches into the header: end the header short of
            # it, or start below it when what's left is too narrow.
            narrow = home[0] - 4 - side
            if narrow >= 3 * (bar_h + 8):
                bar_w = narrow
            else:
                top = home[3] + 4
            list_top = max(top + bar_h + 4, home[3] + 4)

        bar = _plain(lv.obj(root))
        bar.remove_flag(lv.obj.FLAG.SCROLLABLE)
        bar.set_pos(side, top)
        bar.set_size(bar_w, bar_h)
        self.back, _ = ui.button(bar, lv.SYMBOL.LEFT, self.go_back, w=bar_h + 8, h=bar_h - 4, font=font, color=ui.KEY)
        self.back.align(lv.ALIGN.LEFT_MID, 0, 0)
        wide = not (self.small or self.round)
        self.new, _ = ui.button(bar, lv.SYMBOL.PLUS + ("  New folder" if wide else ""), self.ask_folder,
                                h=bar_h - 4, font=font, color=ui.PANEL)
        self.new.align(lv.ALIGN.RIGHT_MID, 0, 0)
        self.title = ui.label(bar, "", font, ui.WHITE)
        self.title.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.bar = bar

        lst = lv.list(root)
        lst.set_pos(side, list_top)
        lst.set_size(W - 2 * side, H - list_top - bottom)
        lst.set_style_bg_color(ui.BG, 0)
        lst.set_style_border_width(0, 0)
        lst.set_style_pad_all(0, 0)
        lst.set_style_pad_row(2, 0)
        self.list = lst

    def _home_corner(self):
        """The shell's corner Home button, where it covers Files: ``(x1, y1,
        x2, y2)`` in ``scope.root``'s coordinates, or None when none is showing."""
        shell = getattr(self.launcher, "shell", None)
        b = getattr(shell, "home_button", None)
        if b is None or b.has_flag(lv.obj.FLAG.HIDDEN):
            return None
        b.update_layout()
        self.scope.root.update_layout()
        a = lv.area_t()
        b.get_coords(a)
        r = lv.area_t()
        self.scope.root.get_coords(r)
        return a.x1 - r.x1, a.y1 - r.y1, a.x2 - r.x1, a.y2 - r.y1

    def _fit_title(self):
        self.bar.update_layout()
        back = not self.back.has_flag(lv.obj.FLAG.HIDDEN)
        new = not self.new.has_flag(lv.obj.FLAG.HIDDEN)
        left = self.back.get_width() + 8 if back else 0
        right = self.bar.get_width() - (self.new.get_width() + 8 if new else 0)
        self.title.set_width(max(20, right - left))
        if self.round and not back:
            self.title.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        else:
            self.title.set_style_text_align(lv.TEXT_ALIGN.LEFT, 0)
        self.title.align(lv.ALIGN.LEFT_MID, left, 0)

    def show(self, folder):
        """List *folder*, or the places when it's None."""
        self.dismiss()
        self.folder = folder
        self.list.clean()
        if folder is None:
            self.places = browse.roots()
            self.title.set_text("Places")
            self.back.add_flag(lv.obj.FLAG.HIDDEN)
            self.new.add_flag(lv.obj.FLAG.HIDDEN)
            self._fit_title()
            for p in self.places:
                if p.path == places.DRIVE:
                    icon = lv.SYMBOL.USB
                elif p.path == places.SD:
                    icon = lv.SYMBOL.SD_CARD
                else:
                    icon = lv.SYMBOL.DRIVE
                self._row(icon, p.label, None, lambda p=p: self.show(p.path))
            self.status.set_text("" if self.places else "nowhere to look")
            return
        self.back.remove_flag(lv.obj.FLAG.HIDDEN)
        self.new.remove_flag(lv.obj.FLAG.HIDDEN)
        place = browse.place_of(folder, self.places)
        top = place is not None and folder == place.path
        self.title.set_text(place.label if top else browse.base(folder))
        self._fit_title()
        # Flash's own listing shows the card's and drive's mount points: they're places of their own.
        skip = (places.SD, places.DRIVE) if top else ()
        try:
            entries = browse.listing(folder, skip=skip)
        except OSError as e:
            self.status.set_text("can't read it: %s" % (e,))
            return
        for e in entries:
            if e.folder:
                self._row(lv.SYMBOL.DIRECTORY, e.name, None, lambda e=e: self.show(e.path), lambda e=e: self.sheet(e.path))
            else:
                self._row(lv.SYMBOL.FILE, e.name, browse.size_text(e.size), lambda e=e: self.sheet(e.path),
                          lambda e=e: self.sheet(e.path))
        n = len(entries)
        self.status.set_text("empty" if not n else "%d item%s" % (n, "" if n == 1 else "s"))

    def _row(self, icon, text, aside, tap, hold=None):
        b = self.list.add_button(icon, text)
        b.set_style_bg_color(ui.PANEL, 0)
        b.set_style_text_color(ui.WHITE, 0)
        b.set_style_text_font(self.font, 0)
        b.set_style_pad_ver(6 if self.small else 12, 0)
        name = b.get_child(b.get_child_count() - 1)
        name.set_long_mode(lv.label.LONG_MODE.DOTS)
        name.set_flex_grow(1)
        if aside:
            ui.label(b, aside, ui.tiny if self.small else ui.small, ui.MUTED)
        # A short tap opens or goes in; a hold doesn't also count as one.
        b.add_event_cb(lambda e: tap(), lv.EVENT.SHORT_CLICKED, None)
        if hold is not None:
            b.add_event_cb(lambda e: hold(), lv.EVENT.LONG_PRESSED, None)
        return b

    def go_back(self):
        """Up a folder; from a place's top, back to the places."""
        if self.folder is None:
            return
        place = browse.place_of(self.folder, self.places)
        if place is None or self.folder == place.path:
            self.show(None)
        else:
            self.show(browse.parent(self.folder))

    def again(self):
        """List the folder shown again, after a change."""
        self.show(self.folder)

    # -- sheets over the list ----------------------------------------------------

    def dismiss(self):
        """Close the sheet or question that's open, and the keyboard."""
        if self.field is not None:
            self.field = None
            keys.hide()
        if self.asking is not None:
            asking, self.asking = self.asking, None
            asking.delete()

    def _cover(self):
        W, H = self.scope.size
        cover = lv.obj(self.scope.root)
        cover.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        cover.set_pos(0, 0)
        cover.set_size(W, H)
        cover.set_style_bg_color(lv.color_hex(0x000000), 0)
        cover.set_style_bg_opa(lv.OPA._60, 0)
        cover.set_style_border_width(0, 0)
        cover.set_style_radius(0, 0)
        cover.remove_flag(lv.obj.FLAG.SCROLLABLE)
        cover.add_event_cb(lambda e: self.dismiss() if e.get_target_obj() == cover else None, lv.EVENT.CLICKED, None)
        return cover

    def _card(self, cover):
        W, H = self.scope.size
        card = lv.obj(cover)
        if self.round:
            card.set_size(W * 7 // 10, lv.SIZE_CONTENT)
            card.set_style_max_height(H * 7 // 10, 0)
        else:
            card.set_size(min(W - 24, SHEET_W), lv.SIZE_CONTENT)
            card.set_style_max_height(H - 16, 0)
        card.center()
        card.set_style_bg_color(ui.PANEL, 0)
        card.set_style_pad_all(8 if self.small else 12, 0)
        card.set_style_pad_row(6, 0)
        card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        return card

    def _heading(self, card, text):
        lbl = ui.label(card, text, self.font, ui.WHITE)
        lbl.set_width(lv.pct(100))
        lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
        if self.round:
            lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        return lbl

    def _choice(self, card, text, cb, color=None):
        b, _ = ui.button(card, text, cb, font=self.font, color=color or ui.KEY)
        b.set_width(lv.pct(100))
        return b

    def sheet(self, path):
        """What can be done with *path*: Files' own actions and the device's."""
        self.dismiss()
        cover = self._cover()
        card = self._card(cover)
        self._heading(card, browse.base(path))
        for label, run in _ordered(fileactions.actions(path)):
            self._choice(card, label, lambda run=run: self._chose(run, path), ui.BAD if label == DELETE else None)
        self._choice(card, "Cancel", self.dismiss, ui.BG)
        self.asking = cover
        return cover

    def _chose(self, run, path):
        self.dismiss()
        try:
            run(self.scope, path)
        except Exception as e:  # noqa: BLE001 - another app's action: say what went wrong, keep Files
            self.status.set_text("didn't work: %s" % (e,))

    def ask(self, title, text, yes, on_yes, field_text=None):
        """A question over the list, with *yes* and Cancel, and a text field
        holding *field_text* when it isn't None. ``on_yes(text)`` is called
        with the field's text, or None without one."""
        self.dismiss()
        W, H = self.scope.size
        box = lv.msgbox(self.scope.root)
        box.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        box.set_width(W * 7 // 10 if self.round else min(W - 16, 420))
        box.add_title(title)
        if text:
            box.add_text(text)
        field = None
        if field_text is not None:
            field = lv.textarea(box.get_content())
            field.set_one_line(True)
            field.set_width(lv.pct(100))
            field.set_text(field_text)
            keys.attach(field)
            # Enter on any keyboard answers yes.
            field.add_event_cb(lambda e: on_yes(field.get_text()), lv.EVENT.READY, None)
        go = box.add_footer_button(yes)
        no = box.add_footer_button("Cancel")
        if yes == DELETE:
            go.set_style_bg_color(ui.BAD, 0)
        go.add_event_cb(lambda e: on_yes(field.get_text() if field is not None else None), lv.EVENT.CLICKED, None)
        no.add_event_cb(lambda e: self.dismiss(), lv.EVENT.CLICKED, None)
        if field is not None:
            box.align(lv.ALIGN.TOP_MID, 0, H // 6 if self.round else 8)  # clear of the keyboard
        else:
            box.center()
        self.asking = box
        if field is not None:
            self.field = field
            keys.show(field)
        return box

    # -- what Files does ------------------------------------------------------------

    def writable(self, path):
        """Make the place *path* is in writable, when it's the card or the drive."""
        place = browse.place_of(path, self.places)
        if place is not None and place.write and not self.writing:
            self.mounted = places.hold(self.scope, write=True)
            self.writing = True

    def _did(self, what, fn):
        try:
            fn()
        except ValueError as e:
            self.status.set_text(str(e))
            return False
        except OSError as e:
            self.status.set_text("couldn't %s: %s" % (what, e))
            return False
        return True

    def ask_folder(self):
        """New folder, in the folder shown."""
        if self.folder is None:
            return
        folder = self.folder

        def made(name):
            self.dismiss()
            self.writable(folder)
            if self._did("make it", lambda: browse.make_folder(folder, name)):
                self.again()

        self.ask("New folder", None, "Make", made, "")

    def ask_rename(self, path):
        """Rename *path*, asking for the new name."""

        def renamed(name):
            self.dismiss()
            self.writable(path)
            if self._did("rename it", lambda: browse.rename(path, name)):
                self.again()

        self.ask(RENAME, None, RENAME, renamed, browse.base(path))

    def ask_delete(self, path):
        """Delete *path*, once the person says yes."""
        if browse.is_dir(path):
            files, folders = browse.count(path)
            text = "Everything in it goes too: %d file%s, %d folder%s." % (
                files, "" if files == 1 else "s", folders, "" if folders == 1 else "s")
        else:
            text = "It can't be brought back."

        def deleted(_):
            self.dismiss()
            self.writable(path)
            if self._did("delete it", lambda: browse.delete(path)):
                self.again()

        self.ask("Delete %s?" % browse.base(path), text, DELETE, deleted)

    def show_info(self, path):
        """*path*'s size, when it changed, and where it is."""
        try:
            rows = browse.info(path)
        except OSError as e:
            self.status.set_text("can't read it: %s" % (e,))
            return
        self.dismiss()
        cover = self._cover()
        card = self._card(cover)
        self._heading(card, browse.base(path))
        for what, text in rows:
            lbl = ui.label(card, "%s: %s" % (what, text), ui.small, ui.WHITE)
            lbl.set_width(lv.pct(100))
            lbl.set_long_mode(lv.label.LONG_MODE.WRAP)
        self._choice(card, "OK", self.dismiss)
        self.asking = cover

    def openers(self, path):
        """The apps on this device that open *path*: ``[(name, title), ...]``."""
        launcher = self.launcher
        if launcher is None:
            return []
        names = launcher.names
        return [a for a in browse.openers(path, launcher.info) if a[0] in names and a[0] != self.scope.name]

    def open(self, path):
        """Open *path* in the app that takes it; ask which when several do."""
        found = self.openers(path)
        if not found:
            self.status.set_text("nothing here opens it")
            return
        if len(found) == 1:
            self.scope.switch(found[0][0], at=path)
            return
        self.dismiss()
        cover = self._cover()
        card = self._card(cover)
        self._heading(card, "Open in")
        for name, title in found:
            self._choice(card, title, lambda name=name: self.scope.switch(name, at=path))
        self._choice(card, "Cancel", self.dismiss, ui.BG)
        self.asking = cover

    def is_place(self, path):
        """Whether *path* is one of the places, which can't be renamed or deleted."""
        return any(p.path == path for p in self.places)


# -- Files' actions, through appkit.fileactions -------------------------------------


def _view(scope):
    return state if state is not None and state.scope is scope else None


def _run_open(scope, path):
    v = _view(scope)
    if v is not None:
        v.open(path)


def _run_rename(scope, path):
    v = _view(scope)
    if v is not None:
        v.ask_rename(path)


def _run_delete(scope, path):
    v = _view(scope)
    if v is not None:
        v.ask_delete(path)


def _run_info(scope, path):
    v = _view(scope)
    if v is not None:
        v.show_info(path)


def _opens(path):
    return state is not None and not browse.is_dir(path) and bool(state.openers(path))


def _movable(path):
    return state is not None and not state.is_place(path)


def _register():
    fileactions.register(OPEN, _opens, _run_open)
    fileactions.register(RENAME, _movable, _run_rename)
    fileactions.register(DELETE, _movable, _run_delete)
    fileactions.register(INFO, lambda path: state is not None, _run_info)


def _unregister():
    for label in (OPEN, RENAME, DELETE, INFO):
        fileactions.unregister(label)


def main(scope):
    global state
    state = View(scope)
    _register()

    def closed():
        global state
        _unregister()
        if state is not None:
            state.dismiss()
        state = None

    scope.on_close(closed)
