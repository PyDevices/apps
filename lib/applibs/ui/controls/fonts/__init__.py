# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Montserrat that draws accented letters: Beyoncé, Sigur Rós, Mötley Crüe.

LVGL's built-in Montserrat stops at ASCII, so a name like those draws with
empty boxes. `use` gives a label the built-in Montserrat of a size with the
rest of Latin-1 (U+00A0 to U+00FF), the curly quotes, the dashes, the bullet,
the ellipsis and the euro sign in front of it. The extra letters come from a
small font made from the same Montserrat Medium (``latin1_<size>``, made by
the repository's ``tools/make_fonts.py``), and every other letter falls
through to the built-in font. It keeps the built-in font's line height and
baseline, so text sits exactly where the built-in font alone would put it::

    from applibs.ui.controls import fonts

    title = lv.label(parent)
    fonts.use(title, 24)
    title.set_text("Sigur Rós")

A size is loaded when the first label asks for it, and freed once the last
label using it is deleted, so a screen pays only for the sizes it draws with:
about as much RAM as its ``latin1_<size>`` data, from 6 KB at 14 px to 35 KB
at 40 px.
"""

import sys

import lvgl as lv

#: The sizes there's a font for: the Montserrat sizes LVGL builds here.
SIZES = (14, 16, 24, 32, 40)

_held = {}  # size -> [font, labels using it]
_sweep_due = [False]


def _load(size):
    if size not in SIZES:
        raise ValueError("applibs.ui.controls.fonts has no font for %r px; it has %r" % (size, SIZES))
    base = getattr(lv, "font_montserrat_%d" % size, None)
    if base is None:
        raise ValueError("this firmware has no Montserrat %d to put the accented letters in front of" % size)
    name = "latin1_%d" % size
    try:
        data = __import__(__name__ + "." + name, None, None, ("DATA",)).DATA
    except ImportError as exc:
        raise ImportError("%s.%s is missing, so accented letters can't draw at %d px: %s" % (__name__, name, size, exc))
    font = lv.binfont_create_from_buffer(data, len(data))
    _forget(name)
    if font is None:
        raise OSError("LVGL couldn't load %s.%s" % (__name__, name))
    font.fallback = base
    # The built-in font's metrics, so a label measures and lays out the same
    # with or without the accented letters.
    font.line_height = base.line_height
    font.base_line = base.base_line
    return font


def _forget(name):
    # LVGL has its own copy now: let the module's bytes go.
    sys.modules.pop(__name__ + "." + name, None)
    pkg = globals()
    if name in pkg:
        del pkg[name]


def _drop(size):
    held = _held[size]
    held[1] -= 1
    if held[1] == 0 and not _sweep_due[0]:
        # Freed after the deletion ends, not inside it: the rest of the
        # screen may still be on its way out with this font set.
        _sweep_due[0] = True
        lv.async_call(_sweep, None)


def _sweep(_):
    _sweep_due[0] = False
    for size in [s for s, held in _held.items() if held[1] == 0]:
        lv.binfont_destroy(_held.pop(size)[0])


def use(obj, size):
    """Draw *obj*'s text in Montserrat *size* with the accented letters, until *obj* is deleted.

    Args:
        obj: An LVGL object; its children inherit the font unless they set their own.
        size: One of `SIZES`.

    Returns:
        The font, for measuring; it is freed once no object using it is left.

    Raises:
        ValueError: *size* isn't in `SIZES`, or the firmware has no built-in
            Montserrat at that size.
        ImportError: Its ``latin1_<size>`` module isn't installed.
    """
    held = _held.get(size)
    if held is None:
        held = _held[size] = [_load(size), 0]
    held[1] += 1
    obj.set_style_text_font(held[0], 0)
    obj.add_event_cb(lambda e: _drop(size), lv.EVENT.DELETE, None)
    return held[0]


def loaded():
    """The sizes loaded now, smallest first."""
    return sorted(_held)
