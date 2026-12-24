# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Where omnipython's ``lib`` is, for the contract scripts that run on their own.

They run on CPython, MicroPython and CircuitPython, so this uses no
``os.path``. The answer is, in order:

1. ``$OMNIPYTHON_LIB``, as given;
2. an ``omnipython/lib`` checkout beside the apps repository;
3. on CPython, the folder an installed ``appdev`` sits in (the venv's
   ``site-packages``, where ``pip install omnipython`` puts omnipython's
   packages).

MicroPython has no third step. ``test_picker.py`` runs its contract under
CPython and under Unix MicroPython, so to run both against an installed wheel,
set ``OMNIPYTHON_LIB`` to that venv's ``site-packages``.

With none of them it stops and says what to set, since a worktree under
``~/gh/builds`` has no checkout beside it.
"""

import os
import sys


def _isdir(path):
    try:
        return bool(os.stat(path)[0] & 0x4000)
    except OSError:
        return False


def find(root):
    """omnipython's ``lib`` folder for the apps repository at *root*."""
    explicit = os.getenv("OMNIPYTHON_LIB")
    if explicit:
        return explicit
    sibling = root + "/../omnipython/lib"
    if _isdir(sibling + "/appdev"):
        return sibling
    if sys.implementation.name == "cpython":
        for entry in sys.path:
            if entry and _isdir(entry + "/appdev"):
                return entry
    raise SystemExit(
        "OMNIPYTHON_LIB is not set, and no omnipython lib was found beside %s or installed: "
        "set OMNIPYTHON_LIB to the lib folder of an omnipython checkout (the one with appdev/ in it), "
        "or install the omnipython package" % root
    )
