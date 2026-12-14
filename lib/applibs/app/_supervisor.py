# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Start a desktop launcher process again when it asks."""

import sys


_SAFE = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_./=:,+@%"


def _quote(arg):
    if arg and all(c in _SAFE for c in arg):
        return arg
    return "'" + arg.replace("'", "'\"'\"'") + "'"


def _take_flag(path):
    import os

    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _quote_windows(arg):
    if arg and not any(c in arg for c in ' \t"&|<>^%'):
        return arg
    return '"' + arg.replace('"', '\\"') + '"'


def supervise(cmd, flag, restart_code, micropython):
    if not cmd:
        raise ValueError("no command to run")
    while True:
        _take_flag(flag)  # a stale one from a run that died
        if micropython:
            import os

            # The child inherits these; they would be shell syntax otherwise,
            # which cmd.exe doesn't have.
            os.putenv("OMNIPYTHON_SUPERVISED", "1")
            os.putenv("APPKIT_RESTART_FILE", flag)
            if sys.platform == "win32":
                # cmd.exe /c drops the first and last quote of the line, so
                # give it a pair of its own. Its status is the exit code.
                code = os.system('"' + " ".join(_quote_windows(a) for a in cmd) + '"')
            else:
                status = os.system(" ".join(_quote(a) for a in cmd))
                code = (status >> 8) & 0xFF if status & 0x7F == 0 else 128 + (status & 0x7F)
        else:
            import os
            import subprocess

            env = dict(os.environ)
            env["OMNIPYTHON_SUPERVISED"] = "1"
            env["APPKIT_RESTART_FILE"] = flag
            code = subprocess.call(cmd, env=env)
        asked = _take_flag(flag)
        if code != restart_code and not asked:
            return code


def rerun_command(name, folder, data_root, bar):
    import gc

    exe = getattr(sys, "executable", None) or (sys.implementation.name + (".exe" if sys.platform == "win32" else ""))
    # What gc reports leaves out the heap's own tables, about 1.2%: add them
    # back and round up, so the child's heap is never the smaller.
    heap = (gc.mem_free() + gc.mem_alloc()) * 259 // 256
    cmd = [exe, "-X", "heapsize=%d" % ((heap + 0xFFFF) & ~0xFFFF)]
    argv = list(sys.argv)
    if not argv or argv[0] in ("", "-c"):
        return cmd + ["-c", "import applibs.app; applibs.app.run(%r, %r, data_root=%r, bar=%r)" % (name, folder, data_root, bar)]
    if argv[0].endswith(".py") or argv[0].endswith(".mpy"):
        return cmd + argv
    return cmd + ["-m"] + argv
