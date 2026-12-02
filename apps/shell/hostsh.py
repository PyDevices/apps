# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""upysh's commands on CPython: the Shell's ``ls``, ``cd`` and the rest on a
computer's files.

micropython-lib's upysh lists a folder with ``os.ilistdir``, which CPython
doesn't have; these are the same commands, used the same way, over CPython's
``os``. ``ls``, ``pwd``, ``clear`` and ``man`` run when typed alone;
``ls("lib")``, ``cd("lib")``, ``cat("boot.py")``, ``head(f, n)``,
``cp(src, dest)``, ``mv(old, new)``, ``rm(path)``, ``mkdir``, ``rmdir`` and
``newfile(path)`` take arguments.
"""

import os
import shutil
import sys

__all__ = ["cat", "cd", "clear", "cp", "head", "ls", "man", "mkdir", "mv", "newfile", "pwd", "rm", "rmdir"]


class LS:
    """``ls`` lists the current folder, ``ls(path)`` another: folders first."""

    def __repr__(self):
        self()
        return ""

    def __call__(self, path="."):
        entries = sorted(os.scandir(path), key=lambda e: e.name)
        for e in entries:
            if e.is_dir():
                print("    <dir> %s" % e.name)
        for e in entries:
            if not e.is_dir():
                try:
                    print("% 9d %s" % (e.stat().st_size, e.name))
                except OSError:
                    print("          %s" % e.name)
        free = shutil.disk_usage(path).free
        print("\n{:,d}k free".format(free // 1024))


class PWD:
    """``pwd``: the current folder."""

    def __repr__(self):
        return os.getcwd()

    def __call__(self):
        return repr(self)


class CLEAR:
    """``clear``: a blank screen."""

    def __repr__(self):
        return "\x1b[2J\x1b[H"

    def __call__(self):
        return repr(self)


def head(f, n=10):
    """Print the first *n* lines of file *f*."""
    with open(f) as fh:
        for _ in range(n):
            line = fh.readline()
            if not line:
                break
            sys.stdout.write(line)


def cat(f):
    """Print file *f*."""
    head(f, 1 << 30)


def cp(s, t):
    """Copy file *s* to *t*, or into *t* when it's a folder."""
    if os.path.isdir(t):
        t = os.path.join(t, os.path.basename(s))
    shutil.copyfile(s, t)


def newfile(path):
    """Write the lines typed next to *path*, until Ctrl-D."""
    print("Type file contents line by line, finish with EOF (Ctrl+D).")
    with open(path, "w") as f:
        while True:
            try:
                line = input()
            except EOFError:
                break
            f.write(line + "\n")


def rm(d, recursive=False):
    """Remove file *d*, or folder *d* and all in it with ``recursive=True``."""
    try:
        if recursive and os.path.isdir(d):
            shutil.rmtree(d)
        else:
            os.remove(d)
    except OSError:
        print("rm of '%s' failed" % d)


class Man:
    """``man``: the commands."""

    def __repr__(self):
        return """
To see this help text again, type "man".

Shell commands:
clear, ls, ls(...), head(...), cat(...), newfile(...)
cp('src', 'dest'), mv('old', 'new'), rm(...)
pwd, cd(...), mkdir(...), rmdir(...)
"""


man = Man()
pwd = PWD()
ls = LS()
clear = CLEAR()

cd = os.chdir
mkdir = os.mkdir
mv = os.rename
rmdir = os.rmdir
