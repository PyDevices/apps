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
without OmniPython's ``boardssdp`` module, and CircuitPython.

Share a hotspot, the network the board runs of its own, has its card in
`hotspot`.
"""

import sys

import lvgl as lv

from applibs.app import wifi as net, settings
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.setting import SettingRow

from . import pages

try:
    import wifi_manager
except ImportError:
    wifi_manager = None  # no Wi-Fi here: no power saving card

try:
    import boardssdp
except ImportError:
    boardssdp = None  # firmware older than the module: no Network folder card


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
    return boardssdp is not None and sys.implementation.name != "circuitpython"


@pages.card("Network", has=_has_power_saving)
def power_saving(scope, parent):
    """The Wi-Fi power saving card: a switch, why it's on or off, and Default."""
    card = pages.box(parent, "Wi-Fi power saving")
    def show():
        on, said = power_save_state()
        switch.set(on)
        why.set_text(said)

    def flipped(on):
        wifi_manager.set_power_save(on)
        show()

    def default():
        wifi_manager.set_power_save(None)
        show()

    round_panel = is_round()
    switch = SettingRow(card, "", "switch", on_change=flipped, subtitle=None if round_panel else "")
    switch.row.set_height(lv.SIZE_CONTENT)
    switch.control.move_to_index(0)
    if round_panel:
        switch.row.set_style_pad_column(8, 0)
    ui.button(switch.row, "Default", default, color=ui.PANEL)
    why = pages.note(card, "") if round_panel else switch.subtitle
    show()
    return card


@pages.card("Network", has=_has_network_folder)
def network_folder(scope, parent):
    """The Network folder card: a switch, and what it does."""
    card = pages.box(parent, "Network folder")
    switch = SettingRow(card, "", "switch", settings.get("network_folder", True), on_change=net.network_folder,
                        subtitle="Show this board in computers' Network folder, where a double click opens its WebREPL page.")
    switch.control.move_to_index(0)
    return card
