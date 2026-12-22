# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Edit one UTF-8 document and save it without truncating the file on failure."""

import errno
import os

from ..files import browse

MAX_BYTES = 32 * 1024
HISTORY_BYTES = 64 * 1024
HISTORY_STEPS = 40
BOM = b"\xef\xbb\xbf"
REGULAR = 0x8000
TYPE_MASK = 0xF000
NO_LINK = (getattr(errno, "ENOSYS", -1), getattr(errno, "ENOTSUP", -1), getattr(errno, "EOPNOTSUPP", -1))


def file_stat(path):
    """Stat a regular file, or return None if the name is free."""
    try:
        st = getattr(os, "lstat", os.stat)(path)
    except OSError as exc:
        if exc.args and exc.args[0] == errno.ENOENT:
            return None
        raise
    if st[0] & TYPE_MASK != REGULAR:
        raise ValueError("Choose a regular file.")
    return st


def read(path):
    """Read a bounded file as bytes, or return None for a missing file."""
    if file_stat(path) is None:
        return None
    with open(path, "rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("This file exceeds 32 KiB.")
    return raw


def _stage(path):
    """Make a private staging directory on the destination filesystem."""
    folder = browse.parent(path)
    for i in range(100):
        work = browse.join(folder, ".texteditor-%d" % i)
        try:
            os.mkdir(work)
            return work
        except OSError as exc:
            if not exc.args or exc.args[0] != errno.EEXIST:
                raise
    raise OSError("No free staging directory in this folder.")


def _publish_new(fresh, path):
    link = getattr(os, "link", None)
    if link is not None:
        try:
            link(fresh, path)
            return
        except OSError as exc:
            # FAT volumes mounted on a computer cannot make hard links.
            if exc.errno not in NO_LINK and getattr(exc, "winerror", None) not in (1, 50):
                raise
    if file_stat(path) is not None:
        raise ValueError("The file changed on disk. Use Save As to keep your edits.")
    os.rename(fresh, path)


def write(path, raw, expected):
    """Publish *raw* if the destination still contains *expected* bytes.

    Pass None for a new file. On ports without replace, move the old file
    to safety first. Some FAT ports unlink the destination inside rename.
    """
    if read(path) != expected:
        raise ValueError("The file changed on disk. Use Save As to keep your edits.")
    if raw == expected:
        return
    work = _stage(path)
    fresh = browse.join(work, "new")
    old = browse.join(work, "original")
    keep = False
    try:
        with open(fresh, "wb") as target:
            if target.write(raw) != len(raw):
                raise OSError("The file write was incomplete.")
            fsync = getattr(os, "fsync", None)
            if fsync is not None:
                target.flush()
                fsync(target.fileno())
        st = file_stat(path)
        if read(path) != expected:
            raise ValueError("The file changed on disk. Use Save As to keep your edits.")
        replace = getattr(os, "replace", None)
        if st is None:
            _publish_new(fresh, path)
        elif replace is not None:
            chmod = getattr(os, "chmod", None)
            if chmod is not None:
                chmod(fresh, st[0] & 0o777)
            replace(fresh, path)
        else:
            os.rename(path, old)
            try:
                os.rename(fresh, path)
            except OSError:
                try:
                    os.rename(old, path)
                except OSError:
                    keep = True
                    raise OSError("The original is still at %s." % old)
                raise
    finally:
        # Leave a recovery copy if the filesystem refused to put it back.
        if not keep:
            for name in (fresh, old):
                try:
                    os.remove(name)
                except OSError:
                    pass
            try:
                os.rmdir(work)
            except OSError:
                pass


def _check_utf8(raw):
    # The embedded interpreters accept some invalid UTF-8 in decode().
    i = 0
    n = len(raw)
    while i < n:
        lead = raw[i]
        i += 1
        if 32 <= lead < 127 or lead in (9, 10, 13):
            continue
        if 0xC2 <= lead <= 0xDF:
            more, low, high = 1, 0x80, 0xBF
        elif 0xE0 <= lead <= 0xEF:
            more = 2
            low = 0xA0 if lead == 0xE0 else 0x80
            high = 0x9F if lead == 0xED else 0xBF
        elif 0xF0 <= lead <= 0xF4:
            more = 3
            low = 0x90 if lead == 0xF0 else 0x80
            high = 0x8F if lead == 0xF4 else 0xBF
        else:
            raise ValueError("Choose a UTF-8 text file.")
        if i + more > n or not low <= raw[i] <= high:
            raise ValueError("Choose a UTF-8 text file.")
        for j in range(i + 1, i + more):
            if not 0x80 <= raw[j] <= 0xBF:
                raise ValueError("Choose a UTF-8 text file.")
        i += more


def _decode(raw):
    bom = raw.startswith(BOM)
    if bom:
        raw = raw[len(BOM):]
    _check_utf8(raw)
    text = raw.decode("utf-8")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cr = text.count("\r")
    lf = text.count("\n")
    paired = text.count("\r\n")
    if not cr:
        return normalized, None, bom, "\n"
    if not lf:
        return normalized, None, bom, "\r"
    if cr == lf == paired:
        return normalized, None, bom, "\r\n"
    # Keep the original endings even when a file mixes them.
    lines = text.split("\n")
    endings = []
    for i, line in enumerate(lines):
        has_lf = i < len(lines) - 1
        crlf = has_lf and line.endswith("\r")
        endings.extend(["\r"] * (line.count("\r") - int(crlf)))
        if has_lf:
            endings.append("\r\n" if crlf else "\n")
    return normalized, tuple(endings), bom, endings[0]


class Document:
    """A document, its saved contents and a bounded undo and redo history."""

    def __init__(self, path=None, raw=b"", recovered=False):
        self.path = path
        self.text, self.endings, self.bom, self.newline = _decode(raw)
        self.saved = None if recovered else (self.text, self.endings)
        self.original = raw if path is not None else None
        self.undo = []
        self.redo = []
        self.costs = []
        self.history_bytes = 0
        self.cursor = 0

    @property
    def dirty(self):
        return self.saved != (self.text, self.endings)

    def bytes(self):
        if self.endings is None:
            text = self.text.replace("\n", self.newline)
        else:
            parts = self.text.split("\n")
            for i, ending in enumerate(self.endings):
                parts[i] += ending
            text = "".join(parts)
        return (BOM if self.bom else b"") + text.encode("utf-8")

    def edit(self, text, cursor, previous_cursor):
        """Record a widget edit, mapping the old endings around its changed span."""
        old = self.text
        if old == text:
            return
        endings = self.endings
        if endings is not None:
            start = 0
            limit = min(len(old), len(text))
            while start < limit and old[start] == text[start]:
                start += 1
            tail = 0
            while tail < limit - start and old[-1 - tail] == text[-1 - tail]:
                tail += 1
            left = old.count("\n", 0, start)
            right = old.count("\n", len(old) - tail)
            middle = text.count("\n", start, len(text) - tail)
            endings = endings[:left] + (self.newline,) * middle + endings[len(endings) - right:]
        size = len(text.encode("utf-8")) + (len(BOM) if self.bom else 0)
        if endings is None and self.newline == "\r\n":
            size += text.count("\n")
        elif endings is not None:
            size += endings.count("\r\n")
        if size > MAX_BYTES:
            raise ValueError("This document exceeds 32 KiB.")
        self.redo.clear()
        self.undo.append((old, self.endings, previous_cursor))
        cost = len(old.encode("utf-8")) + (len(self.endings) * 8 if self.endings is not None else 0)
        self.costs.append(cost)
        self.history_bytes += cost
        while len(self.undo) > HISTORY_STEPS or (len(self.undo) > 1 and self.history_bytes > HISTORY_BYTES):
            self.undo.pop(0)
            self.history_bytes -= self.costs.pop(0)
        self.text, self.endings, self.cursor = text, endings, cursor

    def step(self, backwards, cursor):
        """Undo or redo one edit and return whether anything changed."""
        if backwards:
            if not self.undo:
                return False
            self.redo.append((self.text, self.endings, cursor, self.costs[-1]))
            self.text, self.endings, self.cursor = self.undo.pop()
            self.history_bytes -= self.costs.pop()
        else:
            if not self.redo:
                return False
            text, endings, pos, cost = self.redo.pop()
            self.undo.append((self.text, self.endings, cursor))
            self.costs.append(cost)
            self.history_bytes += cost
            self.text, self.endings, self.cursor = text, endings, pos
        return True

    def save(self, path, expected):
        raw = self.bytes()
        if len(raw) > MAX_BYTES:
            raise ValueError("This document exceeds 32 KiB.")
        write(path, raw, expected)
        self.path = path
        self.original = raw
        self.saved = (self.text, self.endings)
