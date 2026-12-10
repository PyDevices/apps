# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What you can do with a file an app holds: cast it to a TV, send it to a phone.

An app that holds a file (a photo just taken, the song playing) puts a
button beside it::

    fileactions.button(parent, scope, lambda: st["last"])

The button shows while something can take a file, and a tap lists what can
take this one. Each action belongs to whatever does the work, and is offered
while that is running::

    fileactions.register("Cast to", lambda path: path.endswith(".jpg"), cast)
    fileactions.unregister("Cast to")

``test(path)`` says whether the action takes *path*; ``run(scope, path)``
does it, for the app whose *scope* the tap was in. Registering a label again
replaces it.
"""

import lvgl as lv

_actions = []  # (label, test, run), in the order registered
_listeners = []  # called with no arguments when an action comes or goes


def register(label, test, run):
    """Offer *label* on every file *test* accepts; a tap calls ``run(scope, path)``."""
    for i, a in enumerate(_actions):
        if a[0] == label:
            _actions[i] = (label, test, run)
            break
    else:
        _actions.append((label, test, run))
    _tell()


def unregister(label):
    """Stop offering *label*. Unknown labels are ignored."""
    for i, a in enumerate(_actions):
        if a[0] == label:
            del _actions[i]
            _tell()
            return


def offered():
    """The labels registered now, in order."""
    return [a[0] for a in _actions]


def actions(path):
    """``[(label, run), ...]``: the actions that take *path*."""
    return [(label, run) for label, test, run in _actions if test(path)]


def listen(cb):
    """Call ``cb()`` whenever an action is registered or unregistered. Returns *cb*."""
    _listeners.append(cb)
    return cb


def unlisten(cb):
    if cb in _listeners:
        _listeners.remove(cb)


def _tell():
    for cb in _listeners[:]:  # a listener may unlisten
        cb()


# -- on the screen ----------------------------------------------------------------


def button(parent, scope, path_of, text="Share", font=None):
    """A button on *parent* that lists what can be done with ``path_of()``.

    It's hidden while nothing is registered, and while ``path_of()`` is
    None. Returns the LVGL button; call ``refresh(button)`` after the file
    changes, so it shows once there is one.
    """
    b = lv.button(parent)
    lbl = lv.label(b)
    lbl.set_text(text)
    if font is not None:
        lbl.set_style_text_font(font, 0)
    lbl.center()
    b.add_event_cb(lambda e: _tapped(scope, path_of), lv.EVENT.CLICKED, None)
    _buttons[id(b)] = (b, path_of)

    def changed():
        refresh(b)

    listen(changed)
    b.add_event_cb(lambda e: (unlisten(changed), _buttons.pop(id(b), None)), lv.EVENT.DELETE, None)
    refresh(b)
    return b


_buttons = {}  # id(button) -> (button, path_of)


def refresh(b):
    """Show or hide *b*, made by `button`, for the file it holds now."""
    held = _buttons.get(id(b))
    if held is None:
        return
    if _actions and held[1]() is not None:
        b.remove_flag(lv.obj.FLAG.HIDDEN)
    else:
        b.add_flag(lv.obj.FLAG.HIDDEN)


def _tapped(scope, path_of):
    path = path_of()
    if path is not None:
        menu(scope, path)


def menu(scope, path):
    """Over the app's screen, the actions that take *path*, and Cancel.

    Returns the menu's LVGL object; it deletes itself when you choose or
    cancel."""
    root = lv.obj(scope.root)
    root.set_size(lv.pct(100), lv.pct(100))
    root.set_style_bg_color(lv.color_hex(0x000000), 0)
    root.set_style_bg_opa(lv.OPA._60, 0)
    root.set_style_radius(0, 0)
    root.set_style_border_width(0, 0)
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)

    card = lv.obj(root)
    card.set_size(lv.pct(80), lv.SIZE_CONTENT)
    card.center()
    card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    card.set_style_pad_row(8, 0)

    name = lv.label(card)
    name.set_width(lv.pct(100))
    name.set_long_mode(lv.label.LONG_MODE.DOTS)
    name.set_text(path.rsplit("/", 1)[-1])

    def gone():
        root.delete()

    def choose(run):
        gone()
        run(scope, path)

    found = actions(path)
    if not found:
        note = lv.label(card)
        note.set_width(lv.pct(100))
        note.set_long_mode(lv.label.LONG_MODE.WRAP)
        note.set_text("Nothing here takes this kind of file.")
    for label, run in found:
        b = lv.button(card)
        b.set_width(lv.pct(100))
        t = lv.label(b)
        t.set_text(label)
        t.center()
        b.add_event_cb(lambda e, run=run: choose(run), lv.EVENT.CLICKED, None)
    cancel = lv.button(card)
    cancel.set_width(lv.pct(100))
    t = lv.label(cancel)
    t.set_text("Cancel")
    t.center()
    cancel.add_event_cb(lambda e: gone(), lv.EVENT.CLICKED, None)
    root.add_event_cb(lambda e: gone() if e.get_target_obj() == root else None, lv.EVENT.CLICKED, None)
    return root
