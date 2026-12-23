# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open, edit and save a plain-text document from Home."""

import os
import sys

import lvgl as lv
from appdev import lvgl as host
from applibs.app import data, keys, places
from applibs.ui import choice, notice, symbols
from applibs.ui import look as ui

from ..files import browse
from .document import Document, read, write

SHORTCUTS = {
    "ctrl+n": "new",
    "ctrl+o": "open",
    "ctrl+s": "save",
    "ctrl+shift+s": "save_as",
    "ctrl+z": "undo",
    "ctrl+y": "redo",
    "ctrl+shift+z": "redo",
    "ctrl+f": "find",
    "f3": "find_next",
}


def _row(parent):
    row = ui.plain(lv.obj(parent))
    row.set_size(lv.pct(100), lv.SIZE_CONTENT)
    row.set_flex_flow(lv.FLEX_FLOW.ROW)
    row.set_style_pad_column(4, 0)
    return row


class Editor:
    """The document, its toolbar and the dialogs that act on it."""

    def __init__(self, scope):
        self.scope = scope
        self.doc = Document()
        self.dialog = None
        self.query = ""
        self.hit = None
        self.updating = False
        self.before = 0
        self.chord = ""
        self.draft = None
        self.draft_path = None
        self.group = lv.group_create()
        self.launcher = scope.launcher
        shell = self.launcher.shell
        # The editor's Home command asks about edits before leaving.
        if getattr(scope, "bar", None) is not None:
            scope.bar.set_home(False)
        corner = getattr(shell, "home_button", None)
        if corner is not None:
            corner.add_flag(lv.obj.FLAG.HIDDEN)

        root = scope.root
        width, height = scope.size
        self.keyboard_needs_room = height < 300
        compact = width < 600
        self.padding = 6 if compact else 12
        self.button_width = 30 if width < 360 else 40
        self.panel = ui.plain(lv.obj(root))
        self.panel.set_size(lv.pct(100), lv.pct(100))
        self.panel.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.panel.set_style_pad_all(self.padding, 0)
        self.panel.set_style_pad_row(4 if compact else 8, 0)
        root.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self.buttons = {}
        self.toolbar = row = _row(self.panel)
        row.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.button(row, "New", "add", lv.SYMBOL.PLUS, self.new)
        self.button(row, "Open", "folder_open", lv.SYMBOL.DIRECTORY, self.open)
        self.button(row, "Save", "save", lv.SYMBOL.SAVE, self.save, ui.ACCENT)
        self.button(row, "Save As", "save_as", lv.SYMBOL.EDIT, self.save_as)
        self.button(row, "Undo", "undo", lv.SYMBOL.LEFT, self.undo)
        self.button(row, "Redo", "redo", lv.SYMBOL.RIGHT, self.redo)
        self.button(row, "Find", "search", lv.SYMBOL.EYE_OPEN, self.find)
        self.button(row, "Keyboard", "keyboard", lv.SYMBOL.KEYBOARD, self.keyboard)
        if self.launcher.home:
            self.button(row, "Home", "home", lv.SYMBOL.HOME, self.home)

        self.caption = self.line(ui.WHITE)
        field = self.field = lv.textarea(self.panel)
        field.set_width(lv.pct(100))
        field.set_flex_grow(1)
        field.set_placeholder_text("Type here")
        field.set_style_text_font(ui.font, 0)
        field.set_style_pad_all(8 if compact else 14, 0)
        field.set_style_border_color(ui.ACCENT, lv.STATE.FOCUSED)
        field.set_style_bg_color(ui.PANEL, 0)
        field.set_style_text_color(ui.WHITE, 0)
        field.set_text_selection(True)
        field.set_style_bg_color(ui.ACCENT, lv.PART.SELECTED)
        field.set_style_text_color(ui.ink(ui.ACCENT), lv.PART.SELECTED)
        field.add_event_cb(self._insert, lv.EVENT.INSERT, None)
        field.add_event_cb(self._changed, lv.EVENT.VALUE_CHANGED, None)
        self._watch_keys(field)
        self.message = self.line(ui.MUTED)
        self.message.set_text("")
        self.group.add_obj(field)
        keys.focus(self.group)
        lv.group_focus_obj(field)
        self.keyboard_height = 0

        self.listener = self._chord if hasattr(host, "on_key") else None
        scope.on_close(self.close)
        if self.listener is not None:
            host.on_key(self.listener)
        scope.every(80, self._fit_keyboard)
        places.hold(scope)
        self._restore(getattr(scope, "at", None))

    def button(self, row, label, icon, fallback, action, color=None):
        if color is None:
            color = ui.KEY
        button = lv.button(row)
        button.set_size(self.button_width, 32)
        button.set_style_pad_all(0, 0)
        button.set_style_radius(6, 0)
        button.set_style_bg_color(color, 0)
        button.set_style_opa(lv.OPA._50, lv.STATE.DISABLED)
        source = symbols.dsc(icon, 20)
        image = lv.image(button)
        symbols.set_source(image, fallback if isinstance(source, str) else source, 20)
        symbols.tint(image, ui.ink(color))
        image.center()
        button.add_event_cb(lambda _event: action(), lv.EVENT.CLICKED, None)
        self.group.add_obj(button)
        self.buttons[label] = button

    def line(self, color):
        label = ui.label(self.panel, "", ui.small, color)
        label.set_size(lv.pct(100), ui.small.line_height)
        label.set_long_mode(lv.label.LONG_MODE.DOTS)
        return label

    def _refresh(self):
        title = browse.base(self.doc.path) if self.doc.path else "Untitled"
        self.caption.set_text(title + ("  (unsaved)" if self.doc.dirty else ""))
        for action, history in (("Undo", self.doc.undo), ("Redo", self.doc.redo)):
            if history:
                self.buttons[action].remove_state(lv.STATE.DISABLED)
            else:
                self.buttons[action].add_state(lv.STATE.DISABLED)

    def _show_text(self, cursor):
        self.updating = True
        try:
            self.field.clear_selection()
            self.field.set_text(self.doc.text)
            self.field.set_cursor_pos(cursor)
            self.before = cursor
        finally:
            self.updating = False
        self._refresh()

    def _insert(self, _event):
        self.before = self.field.get_cursor_pos()

    def _changed(self, _event):
        if self.updating:
            return
        try:
            self.doc.edit(self.field.get_text(), self.field.get_cursor_pos(), self.before)
        except ValueError as exc:
            self._show_text(self.before)
            self.message.set_text(str(exc))
            return
        self.hit = None
        self.message.set_text("")
        self._refresh()

    def _hide_keyboard(self):
        keys.hide()
        self._fit_keyboard()

    def keyboard(self):
        if keys.is_shown():
            self._hide_keyboard()
        else:
            keys.show(self.field)
            self._fit_keyboard()

    def _fit_keyboard(self, _timer=None):
        height = 0
        if keys.is_shown() and not self._modal():
            kb = keys.keyboard()
            kb.update_layout()
            height = kb.get_height()
        if self.keyboard_height != height:
            self.keyboard_height = height
            self.panel.set_style_pad_bottom(self.padding + height, 0)
            if self.keyboard_needs_room:
                for obj in (self.toolbar, self.caption, self.message):
                    if height:
                        obj.add_flag(lv.obj.FLAG.HIDDEN)
                    else:
                        obj.remove_flag(lv.obj.FLAG.HIDDEN)

    def _watch_keys(self, field):
        # The host also passes a Ctrl chord's letter to LVGL. Block that
        # insertion while still allowing the widget to handle ordinary keys.
        blocked = False

        def before_key(event):
            nonlocal blocked
            key = event.get_key()
            blocked = key == lv.KEY.ESC or (
                self.chord.startswith("ctrl+") and 32 <= key < 127 and
                chr(key).lower() == self.chord.rsplit("+", 1)[-1]
            )

        def before_insert(_event):
            if blocked:
                field.set_insert_replace("")

        def after_key(_event):
            nonlocal blocked
            blocked = False

        field.add_event_cb(before_key, lv.EVENT.KEY | lv.EVENT.PREPROCESS, None)
        field.add_event_cb(before_insert, lv.EVENT.INSERT, None)
        field.add_event_cb(after_key, lv.EVENT.KEY, None)

    def _chord(self, chord, _event):
        self.chord = chord
        if keys.is_shown():
            self._hide_keyboard()
        if self._modal():
            if chord == "escape":
                self.scope.after(1, self._escape)
            return
        method = SHORTCUTS.get(chord)
        if method is not None:
            action = getattr(self, method)
            # A modal can change LVGL's focus group. Open it after the key read.
            self.scope.after(1, lambda t: action() if not self._modal() else None)

    def _escape(self, _timer):
        if self._modal():
            self.dialog.close()
            self._focus()

    def _focus(self):
        lv.group_focus_obj(self.field)

    def _modal(self):
        return self.dialog is not None and self.dialog.is_open()

    def _choose(self, title, options, selected, danger=()):
        self._hide_keyboard()
        self.dialog = choice.choose(title, options, None, selected, on_cancel=self._focus, danger=danger)

    def _ask(self, title, text, yes, action, field=None, danger=False, cancel=True):
        self._hide_keyboard()
        self.dialog = notice.confirm(title, text, yes, action, field=field, danger=danger,
                                     on_no=self._focus, cancel=cancel)
        if self.dialog.field is not None:
            self._watch_keys(self.dialog.field)

    def _error(self, title, exc):
        self._ask(title, str(exc), "OK", self._focus, cancel=False)

    def _protect(self, action):
        if not self.doc.dirty:
            action()
            return

        def choose_action(answer):
            if answer == "Save":
                self.save(after=action)
            else:
                action()

        self._choose("Save changes?", ("Save", "Discard"), choose_action, danger=("Discard",))

    def _install(self, doc):
        self._clear_draft()
        self.doc = doc
        self.hit = None
        self.query = ""
        self.message.set_text("")
        self._show_text(0)
        self._focus()

    def new(self):
        self._protect(lambda: self._install(Document()))

    def home(self):
        def leave():
            self._clear_draft()
            self.doc = Document()
            self.scope.switch(self.launcher.home)

        self._protect(leave)

    def open(self):
        self._hide_keyboard()
        self._browse(browse.parent(self.doc.path) if self.doc.path else None, False)

    def _browse(self, folder, saving):
        title = "Save As" if saving else "Open"
        if folder is None:
            roots = {place.label: place.path for place in browse.roots()}

            def pick(option):
                if option == "Enter path":
                    self._path(saving)
                else:
                    self._browse(roots[option], saving)

            self._choose(title, tuple(roots) + ("Enter path",), pick)
            return

        options = {"Places": lambda: self._browse(None, saving)}
        place = browse.place_of(folder, browse.roots())
        if place is None or folder != place.path:
            parent = browse.parent(folder)
            if parent != folder and not (folder.endswith(":/") or folder.endswith(":")):
                options["Up"] = lambda: self._browse(parent, saving)
        if saving:
            options["Use this folder"] = lambda: self._name(folder)
        try:
            for entry in browse.listing(folder):
                if entry.folder:
                    options[lv.SYMBOL.DIRECTORY + "  " + entry.name] = (
                        lambda path=entry.path: self._browse(path, saving)
                    )
                elif not saving:
                    options[lv.SYMBOL.FILE + "  " + entry.name] = lambda path=entry.path: self._open(path)
        except OSError as exc:
            self._error("Can't list folder", exc)
            return
        title = place.label if place is not None and folder == place.path else browse.base(folder) or folder
        self._choose(title, options, lambda selected: options[selected]())

    def _path(self, saving):
        initial = self.doc.path
        if initial is None:
            folder = next(iter(browse.roots()), None)
            initial = folder.path.rstrip("/") + "/" if folder else ""
            if saving:
                initial += "Untitled.txt"

        def entered(text):
            if not text:
                self._error("No path", "Enter a path to a file.")
                return
            path = text.replace("\\", "/") if sys.platform == "win32" else text
            if not path.startswith("/") and path[1:3] != ":/":
                path = browse.join(os.getcwd().replace("\\", "/"), path)
            if saving:
                self._destination(path)
            else:
                self._open(path)

        self._ask("Save As" if saving else "Open", "Path to the file", "Save" if saving else "Open",
                  entered, field=initial)

    def _open(self, path, guard=True):
        if guard and self.doc.dirty:
            self._protect(lambda: self._open(path, False))
            return
        try:
            raw = read(path)
            if raw is None:
                raise OSError("The file is missing.")
            doc = Document(path, raw)
        except (OSError, ValueError, MemoryError) as exc:
            self._error("Can't open " + browse.base(path), exc)
            return
        self._install(doc)

    def save(self, after=None):
        self._hide_keyboard()
        if self.doc.path is None:
            self.save_as(after)
        else:
            self._save(self.doc.path, self.doc.original, after)

    def save_as(self, after=None):
        self.after_save = after
        self._browse(browse.parent(self.doc.path) if self.doc.path else None, True)

    def _name(self, folder):
        initial = browse.base(self.doc.path) if self.doc.path else "Untitled.txt"

        def named(text):
            try:
                name = browse.check_name(text)
            except ValueError as exc:
                self._error("Can't use that name", exc)
                return
            self._destination(browse.join(folder, name))

        self._ask("Save As", "File name", "Save", named, field=initial)

    def _destination(self, path):
        if path == self.doc.path:
            self._save(path, self.doc.original, self.after_save)
            return
        try:
            current = read(path)
        except (OSError, ValueError) as exc:
            self._error("Can't save " + browse.base(path), exc)
            return
        if current is not None:
            self._ask("Replace " + browse.base(path) + "?", "This file already exists.", "Replace",
                      lambda: self._save(path, current, self.after_save), danger=True)
        else:
            self._save(path, None, self.after_save)

    def _save(self, path, expected, after):
        try:
            place = browse.place_of(path, browse.roots())
            if place is not None and place.write:
                places.hold(self.scope, write=True)
            self.doc.save(path, expected)
        except (OSError, ValueError, MemoryError) as exc:
            self._error("Can't save " + browse.base(path), exc)
            return
        self._clear_draft()
        self._refresh()
        self.message.set_text("Saved")
        self._focus()
        if after is not None:
            after()

    def _history(self, backwards):
        self._hide_keyboard()
        if self.doc.step(backwards, self.field.get_cursor_pos()):
            self.hit = None
            self._show_text(self.doc.cursor)
            self.message.set_text("")
        self._focus()

    def undo(self):
        self._history(True)

    def redo(self):
        self._history(False)

    def find(self):
        self._ask("Find", "", "Find next", self.find_next, field=self.query)

    def find_next(self, query=None):
        if query is not None and query != self.query:
            self.query = query
            self.hit = None
        self._focus()
        if not self.query:
            if query is None:
                self.find()
            return
        start = self.hit + len(self.query) if self.hit is not None else self.field.get_cursor_pos()
        hit = self.doc.text.find(self.query, start)
        self.field.clear_selection()
        if hit < 0:
            hit = self.doc.text.find(self.query)
        if hit < 0:
            self.hit = None
            self.message.set_text("No match")
            return
        self.hit = hit
        end = hit + len(self.query)
        self.field.set_cursor_pos(end)
        label = self.field.get_label()
        cast = getattr(lv.label, "__cast__", None)
        if cast is not None:
            label = cast(label)
        label.set_text_selection_start(hit)
        label.set_text_selection_end(end)
        label.invalidate()
        self.message.set_text("Match at line %d" % (self.doc.text.count("\n", 0, hit) + 1))

    def _restore(self, at):
        self._refresh()
        try:
            self.draft_path = data.join(self.scope.data_dir, "draft.txt").replace("\\", "/")
            self.draft = read(self.draft_path)
            if self.draft is not None:
                self.doc = Document(raw=self.draft, recovered=True)
                self._show_text(0)
                self.message.set_text("Recovered unsaved text")
        except (OSError, ValueError, MemoryError) as exc:
            print("Text Editor: can't read the recovery file: %s" % exc)
            self.message.set_text("Can't read the recovery file")
        if isinstance(at, str) and at:
            self._open(at)

    def _clear_draft(self):
        if self.draft is not None:
            try:
                # A draft left by another window still belongs to that window.
                if read(self.draft_path) == self.draft:
                    os.remove(self.draft_path)
            except (OSError, ValueError) as exc:
                print("Text Editor: can't clear the recovery file: %s" % exc)
            self.draft = None

    def close(self):
        if self.listener is not None:
            host.off_key(self.listener)
        # The desktop can deinitialize LVGL before closing the app scope.
        if lv.is_initialized():
            keys.hide()
            if self._modal():
                self.dialog.close()
            keys.release(self.group)
            self.group.delete()
        if self.doc.dirty and self.draft_path is not None:
            try:
                write(self.draft_path, self.doc.bytes(), self.draft)
            except (OSError, ValueError, MemoryError) as exc:
                print("Text Editor: can't recover unsaved text: %s" % exc)


def main(scope):
    Editor(scope)
