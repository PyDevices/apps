# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Let a knob, a mouse wheel or a keypad reach a control.

LVGL puts its own buttons and sliders in the focus group, but a control
drawn from plain objects, as these are, joins only when asked. `join` puts
one in a group, with a ring that shows while a knob has it, and another
colour while the knob turns its value (LVGL's edit mode). `knob_toggles`
lets a knob's press switch between moving focus and turning the control,
which LVGL does by itself only for its own sliders and rollers.
"""

import lvgl as lv

from ._safe import safe

#: The ring's colours, when the theme names none: focus, then turning.
FOCUS = 0x26A69A
TURNING = 0xFFC107


def join(obj, group, theme=None):
    """Put *obj* in *group* (none: nothing happens) and `ring` it. Returns *obj*."""
    if group is None:
        return obj
    group.add_obj(obj)
    return ring(obj, theme)


def ring(obj, theme=None):
    """Ring *obj* while a knob has it, in another colour while the knob
    turns it. Returns *obj*."""
    theme = theme or {}
    obj.set_style_outline_color(lv.color_hex(theme.get("legend_lit", FOCUS)), lv.STATE.FOCUS_KEY)
    obj.set_style_outline_width(2, lv.STATE.FOCUS_KEY)
    obj.set_style_outline_pad(2, lv.STATE.FOCUS_KEY)
    obj.set_style_outline_color(lv.color_hex(theme.get("amber", TURNING)), lv.STATE.EDITED)
    obj.set_style_outline_width(3, lv.STATE.EDITED)
    return obj


def by_knob():
    """True when LVGL is handling a knob, a wheel's click or a key now, not a pointer."""
    indev = lv.indev_active()
    return indev is not None and indev.get_type() != lv.INDEV_TYPE.POINTER


def knob_toggles(obj, held=None):
    """A knob's press on *obj* switches its group between moving focus and
    turning *obj*, so one knob can do both. ``held()``, when given, says
    the group is held turning (a mouse with a second wheel to move focus),
    and the press then leaves it so."""

    def clicked(_e):
        if not by_knob() or (held is not None and held()):
            return
        group = obj.get_group()
        if group is not None:
            group.set_editing(not group.get_editing())

    obj.add_event_cb(safe(clicked), lv.EVENT.CLICKED, None)
    return obj
