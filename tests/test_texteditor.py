# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check Text Editor's file safety and the real LVGL editing controls."""

import errno
import json
from importlib.util import find_spec
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HAS_DISPLAY = find_spec("lvgl") is not None and find_spec("appdev") is not None

if HAS_DISPLAY:
    import lvgl as lv
    import _headless
    from appdev import lvgl as host
    from applibs.app import keys, openwith
    from apps.texteditor import Editor, document


ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(HAS_DISPLAY, "needs LVGL and appdev")
class TextEditorFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "notes.txt"

    def test_close_after_lvgl_deinit_still_writes_the_draft(self):
        doc = document.Document()
        doc.edit("unsaved text", 12, 0)
        editor = SimpleNamespace(
            listener=object(), group=mock.Mock(), _modal=mock.Mock(return_value=False),
            doc=doc, draft_path=str(self.path), draft=None,
        )
        with (
            mock.patch.object(lv, "is_initialized", return_value=False),
            mock.patch.object(host, "off_key") as off_key,
            mock.patch.object(keys, "hide") as hide,
            mock.patch.object(keys, "release") as release,
        ):
            Editor.close(editor)
        off_key.assert_called_once_with(editor.listener)
        hide.assert_not_called()
        editor._modal.assert_not_called()
        release.assert_not_called()
        editor.group.delete.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b"unsaved text")

    def test_utf8_bom_and_mixed_line_endings_survive_an_edit(self):
        original = document.BOM + "Café\r\nSecond\rThird\nEnd".encode()
        self.path.write_bytes(original)
        doc = document.Document(str(self.path), document.read(str(self.path)))
        self.assertEqual(doc.text, "Café\nSecond\nThird\nEnd")
        self.assertFalse(doc.dirty)
        doc.edit(doc.text + "\nDone", len(doc.text) + 5, len(doc.text))
        self.assertTrue(doc.dirty)
        doc.save(str(self.path), doc.original)
        self.assertEqual(self.path.read_bytes(), original + b"\r\nDone")
        self.assertFalse(doc.dirty)
        doc.step(True, doc.cursor)
        self.assertTrue(doc.dirty)
        self.assertEqual(doc.bytes(), original)
        doc.step(False, doc.cursor)
        self.assertFalse(doc.dirty)

    def test_bad_encoding_and_oversized_files_are_rejected(self):
        for raw in (b"\0", b"\xff", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                document.Document(raw=raw)
        self.path.write_bytes(b"a" * document.MAX_BYTES)
        self.assertEqual(len(document.read(str(self.path))), document.MAX_BYTES)
        doc = document.Document(raw=self.path.read_bytes())
        with self.assertRaises(ValueError):
            doc.edit(doc.text + "é", document.MAX_BYTES + 1, document.MAX_BYTES)
        self.assertFalse(doc.dirty)
        self.path.write_bytes(b"a" * (document.MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "32 KiB"):
            document.read(str(self.path))

    def test_save_conflict_keeps_both_versions(self):
        self.path.write_bytes(b"old")
        doc = document.Document(str(self.path), b"old")
        doc.edit("mine", 4, 0)
        self.path.write_bytes(b"another edit")
        with self.assertRaisesRegex(ValueError, "changed on disk"):
            doc.save(str(self.path), doc.original)
        self.assertEqual(self.path.read_bytes(), b"another edit")
        self.assertEqual(doc.text, "mine")
        self.assertTrue(doc.dirty)

    def test_publish_failure_preserves_existing_file(self):
        for has_replace in (True, False):
            with self.subTest(has_replace=has_replace):
                self.path.write_bytes(b"original")
                rename = document.os.rename

                def publish(source, target):
                    if source.endswith("/new"):
                        raise OSError(errno.ENOSPC, "disk full")
                    rename(source, target)

                with mock.patch.object(document.os, "replace", publish if has_replace else None):
                    with mock.patch.object(document.os, "rename", publish):
                        with self.assertRaises(OSError):
                            document.write(str(self.path), b"replacement", b"original")
                self.assertEqual(self.path.read_bytes(), b"original")
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipUnless(hasattr(__import__("os"), "link"), "needs os.link")
    def test_new_files_can_be_saved_on_filesystems_without_hard_links(self):
        with mock.patch.object(document.os, "link", side_effect=OSError(errno.ENOTSUP, "no links")):
            document.write(str(self.path), b"new", None)
        self.assertEqual(self.path.read_bytes(), b"new")

    def test_rename_refused_twice_leaves_a_recovery_copy(self):
        self.path.write_bytes(b"original")
        rename = document.os.rename

        def publish(source, target):
            if target == str(self.path):
                raise OSError(errno.EIO, "storage failure")
            rename(source, target)

        with mock.patch.object(document.os, "replace", None), mock.patch.object(document.os, "rename", publish):
            with self.assertRaisesRegex(OSError, "original is still at"):
                document.write(str(self.path), b"replacement", b"original")
        self.assertEqual((self.path.parent / ".texteditor-0" / "original").read_bytes(), b"original")

    def test_empty_new_file_and_undo_branch(self):
        doc = document.Document()
        doc.save(str(self.path), None)
        self.assertEqual(self.path.read_bytes(), b"")
        doc.edit("a", 1, 0)
        doc.edit("ab", 2, 1)
        doc.step(True, 2)
        doc.edit("ax", 2, 1)
        self.assertFalse(doc.step(False, 2))
        self.assertTrue(doc.step(True, 2))
        self.assertEqual((doc.text, doc.cursor), ("a", 1))

    def test_files_handoff_includes_text_and_excludes_binary_types(self):
        info = json.loads((ROOT / "apps" / "texteditor" / "app.json").read_text())
        handlers = {"texteditor": info}
        self.assertEqual(openwith.handlers("Notes.TXT", handlers), [("texteditor", "Text Editor")])
        self.assertEqual(openwith.handlers("README.md", handlers), [("texteditor", "Text Editor")])
        self.assertEqual(openwith.handlers("Sound.mp3", handlers), [])


@unittest.skipUnless(HAS_DISPLAY, "needs LVGL and appdev")
class TextEditorScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _headless.display(320, 240)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "notes.txt"
        self.path.write_bytes(b"line one\r\nline two\r\n")
        self.open_editor(str(self.path))

    def open_editor(self, at):
        previous = lv.screen_active()
        root = lv.obj(None)
        lv.screen_load(root)
        self.addCleanup(root.delete)
        self.addCleanup(lv.screen_load, previous)
        callbacks = []
        self.switched = []
        self.calls = []
        self.editor = Editor(SimpleNamespace(
            root=root, size=(320, 240), launcher=SimpleNamespace(home="home", shell=None),
            at=at, data_dir=str(self.folder), on_close=callbacks.append,
            every=lambda ms, fn: None, after=lambda ms, fn: self.calls.append(fn),
            switch=self.switched.append,
        ))
        self.close_editor = lambda: self._close_callbacks(callbacks)
        self.addCleanup(self.close_editor)

    def _close_callbacks(self, callbacks):
        while callbacks:
            callbacks.pop(0)()

    def test_toolbar_and_keyboard_fit_the_minimum_screen(self):
        editor = self.editor
        editor.panel.update_layout()
        for name, button in editor.buttons.items():
            rect = lv.area_t()
            button.get_coords(rect)
            self.assertLess(rect.x2, 320, name)
        editor.keyboard()
        editor.panel.update_layout()
        self.assertTrue(keys.is_shown())
        self.assertGreater(editor.field.get_height(), 20)
        editor.keyboard()
        self.assertFalse(keys.is_shown())

    def test_window_close_recovers_unsaved_text_as_untitled(self):
        first = self.editor
        first.field.add_text("draft ")
        self.close_editor()
        self.open_editor(None)
        self.assertIsNone(self.editor.doc.path)
        self.assertTrue(self.editor.doc.dirty)
        self.assertEqual(self.editor.field.get_text(), "draft line one\nline two\n")
        self.assertEqual(self.path.read_bytes(), b"line one\r\nline two\r\n")

    def test_cancel_and_failed_open_keep_unsaved_document(self):
        editor = self.editor
        editor.field.add_text("edited ")
        self.assertTrue(editor.doc.dirty)
        editor.new()
        editor.dialog._cancel()
        editor._open(str(self.folder / "missing.txt"))
        editor.dialog._chose(1)
        self.assertTrue(editor.dialog.is_open())
        editor.dialog._yes()
        self.assertEqual(editor.doc.path, str(self.path))
        self.assertEqual(editor.field.get_text(), "edited line one\nline two\n")
        self.assertEqual(self.path.read_bytes(), b"line one\r\nline two\r\n")
        editor.home()
        editor.dialog._cancel()
        self.assertEqual(self.switched, [])
        editor.home()
        editor.dialog._chose(0)
        self.assertEqual(self.switched, ["home"])
        self.assertEqual(self.path.read_bytes(), b"edited line one\r\nline two\r\n")

    def test_save_as_requires_confirmation_and_switches_path_only_on_save(self):
        editor = self.editor
        other = self.folder / "other.txt"
        other.write_bytes(b"leave me")
        editor.field.add_text("edited ")
        editor.after_save = None
        editor._destination(str(other))
        editor.dialog._no()
        self.assertEqual(other.read_bytes(), b"leave me")
        self.assertEqual(editor.doc.path, str(self.path))
        self.assertTrue(editor.doc.dirty)
        editor._destination(str(other))
        editor.dialog._yes()
        self.assertEqual(other.read_bytes(), b"edited line one\r\nline two\r\n")
        self.assertEqual(self.path.read_bytes(), b"line one\r\nline two\r\n")
        self.assertEqual(editor.doc.path, str(other))
        self.assertFalse(editor.doc.dirty)

    def test_ctrl_find_does_not_type_and_find_next_wraps(self):
        editor = self.editor
        editor._chord("ctrl+f", None)
        editor.group.send_data(ord("f"))
        self.assertEqual(editor.field.get_text(), "line one\nline two\n")
        self.calls.pop()(None)
        editor.dialog.field.set_text("line")
        editor.dialog._yes()
        self.assertEqual(editor.hit, 0)
        editor.find_next()
        self.assertEqual(editor.hit, 9)
        editor.find_next()
        self.assertEqual(editor.hit, 0)
        self.assertFalse(editor.doc.dirty)
