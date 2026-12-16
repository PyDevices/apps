# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Device page: the board's name, how bright its screen is, how
the clock reads, and which releases Update offers.

Device name is the name the board shows everywhere: its hostname on the
network, its Bluetooth and BLE names, and the USB sound card's name on a
computer. It is saved with ``boarddev.name``, where the board keeps its Wi-Fi
networks, and the radios take it up from the next start. An empty name puts
the board back on its default, ``omnipython-`` and the end of its unique ID.

Brightness is how bright the screen is, saved for every start after and
kept when a desk app's screen goes dark at night and comes back. The card is
only there on a board whose backlight can dim: one on a PWM output, or a panel
that takes a brightness command. A backlight on a plain pin, and a computer's
window, only go on and off.

Clock switches the time in the status bar between 12-hour (``2:05 PM``),
the default, and 24-hour (``14:05``). It's kept in ``settings.json`` and
the bar follows at its next tick.

Look is the device's accent colour and light or dark. Every app opened
after takes it (`applibs.ui.theme`); Settings redraws itself at once. An app
with a face of its own, such as Eye Camera or an instrument, keeps it.

Updates says what the Update app offers: final releases only, or, with
pre-releases on, the newest release of any kind, release candidates and
development releases too.
"""

import lvgl as lv

from applibs.app import backlight, clock, keys
from applibs.ui import theme
from applibs.ui.setting import SettingRow
from applibs.ui.textfield import TextField
from applibs.ui import look as ui
from applibs.app import updates

from . import pages

try:
    import boarddev
except ImportError:
    boarddev = None

NAME_HINT = "Letters, digits and hyphens, up to %d. Empty goes back to the default. The network and Bluetooth use it from the next start."


def save_name(text):
    """Save *text* as the board's name, or go back to the default when it's
    empty. Returns what to tell the user; a name the board can't take says why."""
    text = text.strip()
    try:
        boarddev.name(text or None)
    except ValueError as e:
        return str(e)
    except OSError as e:  # CircuitPython, with CIRCUITPY mounted on a computer
        return "Not saved: %s" % (e,)
    return "Saved: %s. Restart the board to use it everywhere." % (boarddev.name(),)


@pages.card("Device")
def device_name(scope, parent):
    """The Device name card: the name in a field, and Save."""
    card = pages.box(parent, "Device name")
    row = pages.row(card)
    field = TextField(row, text=boarddev.name(), max_length=boarddev.NAME_MAX,
                      accept="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")
    field.row.set_flex_grow(1)
    said = pages.note(card, NAME_HINT % boarddev.NAME_MAX)

    def save():
        said.set_text(save_name(field.text()))
        field.set_text(boarddev.name())
        keys.hide()

    ui.button(row, "Save", save, color=ui.PANEL)
    # Enter on any keyboard saves too.
    field.field.add_event_cb(lambda e: save(), lv.EVENT.READY, None)
    return card


@pages.card("Device", has=backlight.can_dim)
def brightness(scope, parent):
    """The Brightness card: a slider, saved when the finger lifts."""
    card = pages.box(parent, "Brightness")
    def released(value):
        failed = backlight.set_level(value)
        if failed:
            said.set_text(failed)
            said.remove_flag(lv.obj.FLAG.HIDDEN)

    slider = SettingRow(card, "", "slider", backlight.level(), lo=backlight.LOW, hi=backlight.FULL,
                        on_change=lambda value: backlight.set_level(value, save=False), on_release=released)
    slider.row.set_height(24)
    said = pages.note(card, "")
    said.add_flag(lv.obj.FLAG.HIDDEN)
    return card


LIGHT_HINT = "Light screens behind the apps. Apps opened next take the look."
#: A swatch's size, and its ring's width when it's the accent in use.
SWATCH = 36
RING = 3


def _restyle(scope):
    # Not inside the tap's own event: the redraw deletes what was tapped.
    if pages.on_look is not None:
        scope.after(1, lambda *a: pages.on_look())


@pages.card("Device")
def look(scope, parent):
    """The Look card: a swatch for each accent, and a switch for light mode."""
    card = pages.box(parent, "Look")
    swatches = pages.row(card)
    swatches.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
    said = pages.note(card, "")
    said.add_flag(lv.obj.FLAG.HIDDEN)  # only for a look that couldn't be saved
    now = theme.accent()
    for name, rgb in theme.ACCENTS:
        b = lv.button(swatches)
        b.set_size(SWATCH, SWATCH)
        b.set_style_radius(SWATCH // 2, 0)
        b.set_style_bg_color(lv.color_hex(rgb), 0)
        b.set_style_border_color(ui.TEXT, 0)
        b.set_style_border_width(RING if name == now else 0, 0)
        b.set_style_shadow_width(0, 0)
        b.set_ext_click_area(4)

        def picked(e, name=name):
            failed = theme.set_accent(name)
            if failed:
                said.set_text(failed)
                said.remove_flag(lv.obj.FLAG.HIDDEN)
                return
            _restyle(scope)

        b.add_event_cb(picked, lv.EVENT.CLICKED, None)
    def switched(on):
        failed = theme.set_light(on)
        if failed:
            said.set_text(failed)
            said.remove_flag(lv.obj.FLAG.HIDDEN)
            return
        _restyle(scope)

    switch = SettingRow(card, "", "switch", theme.light(), on_change=switched, subtitle=LIGHT_HINT)
    switch.control.move_to_index(0)
    return card


HOUR24_HINT = "Show the time as 14:05 rather than 2:05 PM."


@pages.card("Device")
def clock_format(scope, parent):
    """The Clock card: a switch for the 24-hour clock, and what it does."""
    card = pages.box(parent, "Clock")
    switch = SettingRow(card, "", "switch", clock.hour24(), on_change=clock.set_hour24, subtitle=HOUR24_HINT)
    switch.control.move_to_index(0)
    return card


PRE_HINT = "Offer pre-releases in Update: release candidates and development releases as well as finals."


@pages.card("Device")
def update_channel(scope, parent):
    """The Updates card: a switch for pre-releases, and what it does."""
    card = pages.box(parent, "Updates")
    switch = SettingRow(card, "", "switch", updates.pre(), on_change=updates.set_pre, subtitle=PRE_HINT)
    switch.control.move_to_index(0)
    return card
