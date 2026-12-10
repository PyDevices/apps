# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Network page: the networks, Wi-Fi power saving and the Network folder.

Networks opens the picker's list of networks: the Wi-Fi ones in range, to
join or forget, and Ethernet or a phone's tethering where there is one.

Wi-Fi power saving lets the radio sleep between the access point's beacons:
it saves battery, and every reply to the board waits for the radio to wake.
It is on by default when a battery is fitted, and while Bluetooth runs, which
needs the radio to sleep to share its antenna; otherwise it's off. A choice
made here is remembered by ``wifi_manager``, and Default forgets it. The card
says which it is. A board without ``wifi_manager`` has no such card.

Network folder lists the board in computers' Network folder (Windows' File
Explorer) under its name, where a double click opens its WebREPL page. It's on
by default. The card is left out where the board can't be listed: firmware
without OmniPython's ``ssdp`` module, and CircuitPython.

Share a hotspot, the network the board runs of its own, has its card in
`hotspot`.
"""

import sys

import lvgl as lv

from applibs.app import wifi as net, settings
from applibs.ui import look as ui

from . import pages

try:
    import wifi_manager
except ImportError:
    wifi_manager = None  # no Wi-Fi here: no power saving card

try:
    from omnipython import ssdp
except ImportError:
    ssdp = None  # firmware older than the module: no Network folder card


pages.connections("Network", "Networks", ("net",))


def _wifi_call(name):
    """``wifi_manager``'s *name* called, or None where this version hasn't it."""
    fn = getattr(wifi_manager, name, None)
    try:
        return fn() if fn is not None else None
    except Exception:  # a reading that fails says nothing either way
        return None


def power_save_state():
    """``(on, why)``: whether Wi-Fi power saving is on, and why: "Set by you",
    or what makes it the default ("On by default: a battery is fitted")."""
    chosen = (_wifi_call("_settings") or {}).get("power_save")
    bluetooth = _wifi_call("_bluetooth_on")
    if chosen is not None:
        if not chosen and bluetooth:
            return True, "On while Bluetooth runs: it shares the antenna. Off is kept for after."
        return bool(chosen), "Set by you."
    if bluetooth:
        return True, "On by default: Bluetooth is running."
    if wifi_manager.power_save():
        return True, "On by default: a battery is fitted."
    return False, "Off by default: no battery is fitted."


def _has_power_saving():
    return hasattr(wifi_manager, "set_power_save")


def _has_network_folder():
    return ssdp is not None and sys.implementation.name != "circuitpython"


@pages.card("Network", has=_has_power_saving)
def power_saving(scope, parent):
    """The Wi-Fi power saving card: a switch, why it's on or off, and Default."""
    card = pages.box(parent, "Wi-Fi power saving")
    row = pages.row(card)
    sw = lv.switch(row)
    sw.set_ext_click_area(8)
    why = ui.label(row, "", ui.small, ui.MUTED)
    why.set_flex_grow(1)
    why.set_long_mode(lv.label.LONG_MODE.WRAP)

    def show():
        on, said = power_save_state()
        if on:
            sw.add_state(lv.STATE.CHECKED)
        else:
            sw.remove_state(lv.STATE.CHECKED)
        why.set_text(said)

    def flipped(e):
        wifi_manager.set_power_save(sw.has_state(lv.STATE.CHECKED))
        show()

    def default():
        wifi_manager.set_power_save(None)
        show()

    sw.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)
    ui.button(row, "Default", default, color=ui.PANEL)
    show()
    return card


@pages.card("Network", has=_has_network_folder)
def network_folder(scope, parent):
    """The Network folder card: a switch, and what it does."""
    card = pages.box(parent, "Network folder")
    row = pages.row(card)
    sw = lv.switch(row)
    sw.set_ext_click_area(8)
    if settings.get("network_folder", True):
        sw.add_state(lv.STATE.CHECKED)
    why = ui.label(row, "Show this board in computers' Network folder, where a double click opens its WebREPL page.", ui.small, ui.MUTED)
    why.set_flex_grow(1)
    why.set_long_mode(lv.label.LONG_MODE.WRAP)

    def flipped(e):
        net.network_folder(sw.has_state(lv.STATE.CHECKED))

    sw.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)
    return card
