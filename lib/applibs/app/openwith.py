# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open a file in the app that handles it.

An app says which files it opens with ``"opens"`` in its ``app.json``, by
their endings::

    {"name": "mp3", "title": "MP3", "opens": [".mp3"]}

Any app can then hand a file on. One app that opens it starts with the file
(``scope.at`` is its path); when several do, a list asks which::

    from applibs.app import openwith

    if not openwith.open(scope, "/sd/Music/song.mp3"):
        status.set_text("nothing here opens it")

`handlers` says which apps open a file without opening it, for a button that
should only show when something can. The app asking is never among them.
"""


def ending(path):
    """*path*'s ending in lower case, with its dot (``".mp3"``), or ``""``."""
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


def handlers(path, info, names=None, skip=()):
    """The apps that open *path*: ``[(name, title), ...]`` in title order.

    Args:
        path: the file.
        info: each app's ``app.json``, by name (a launcher's ``info``).
        names: the apps this device runs (a launcher's ``names``); an app
            whose ``app.json`` is there but which can't run here is left out.
            None takes every app in *info*.
        skip: names to leave out, such as the app asking.
    """
    e = ending(path)
    if not e:
        return []
    found = []
    for name, app in info.items():
        if name in skip or (names is not None and name not in names):
            continue
        if e in [x.lower() for x in app.get("opens", ())]:
            found.append((name, app.get("title", name)))
    found.sort(key=lambda a: a[1].lower())
    return found


def scope_handlers(scope, path):
    """`handlers` for the app whose *scope* this is: what its launcher runs,
    without the app itself. Empty with no launcher."""
    launcher = getattr(scope, "launcher", None)
    if launcher is None:
        return []
    return handlers(path, launcher.info, launcher.names, skip=(scope.name,))


def open(scope, path, title="Open with"):
    """Open *path* in the app that handles it, from the app whose *scope*
    this is: straight into it when one app does, after asking which when
    several do (a list titled *title*).

    Returns:
        int: How many apps open it. 0 opens nothing; say so.
    """
    found = scope_handlers(scope, path)
    if len(found) == 1:
        scope.switch(found[0][0], at=path)
    elif found:
        from applibs.ui import choice

        by_title = {t: n for n, t in found}
        choice.choose(title, [t for _, t in found], None, lambda t: scope.switch(by_title[t], at=path))
    return len(found)
