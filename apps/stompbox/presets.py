# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Boards: a whole chain saved under a name, and the starter boards.

A board is plain JSON, the same on a computer, a board and in the browser::

    {"name": "Crunch",
     "pedals": [{"name": "Overdrive", "on": true, "patch": 0,
                 "macros": [64, 64, 100, 127, 64, 127, 64]}]}

Saved boards go in the app's data folder (`applibs.app.data.app_dir`), one file
each. The starter boards ship with the app in ``boards.json``.
"""

import json
import os

from . import effects


# applibs.app is imported where a board is read or kept, not with the module: it
# brings the shell and LVGL, which the engine and its checks do without.
def _appdata():
    from applibs.app import data

    return data

FOLDER = "boards"


def folder():
    """The folder saved boards live in, made on first use."""
    appdata = _appdata()
    path = appdata.join(appdata.app_dir("stompbox"), FOLDER)
    appdata.makedirs(path)
    return path


def _file_name(name):
    keep = []
    for ch in name:
        keep.append(ch if (ch.isalpha() or ch.isdigit() or ch in " -_") else "_")
    return "".join(keep).strip() or "board"


def starters():
    """The boards that ship with the app, as dicts, in their order."""
    try:
        from applibs.app import assets

        return json.loads(assets.read(effects._app_file("boards.json")))
    except (OSError, ValueError):
        return []


def saved():
    """The boards saved here, by name."""
    try:
        names = os.listdir(folder())
    except OSError:
        return []
    found = []
    for n in names:
        if n.endswith(".json"):
            board = read(_appdata().join(folder(), n))
            if board is not None:
                found.append(board)
    found.sort(key=lambda b: b["name"].lower())
    return found


def read(path):
    try:
        with open(path) as f:
            board = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(board, dict) or "pedals" not in board:
        return None
    board.setdefault("name", path.rsplit("/", 1)[-1][:-5])
    return board


def save(name, pedals):
    """Save *pedals* (`effects.Pedal` each) as board *name*, over any board
    of that name. Returns the path."""
    board = {"name": name, "pedals": [p.state() for p in pedals]}
    path = _appdata().join(folder(), _file_name(name) + ".json")
    with open(path, "w") as f:
        json.dump(board, f)
    return path


def pedals(board):
    """The pedals a board holds, and the names it held that this build
    doesn't carry (those are left out)."""
    carried = set(effects.names())
    got, missing = [], []
    for d in board.get("pedals", ()):
        if d.get("name") in carried:
            got.append(effects.Pedal.from_state(d))
        else:
            missing.append(str(d.get("name")))
    return got, missing
