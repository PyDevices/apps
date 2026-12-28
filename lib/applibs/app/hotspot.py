# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Share a hotspot: the board runs a Wi-Fi network of its own.

Turn it on in Settings, on the Network page. A phone or computer then lists
the board's network, joins it with the password the card shows, and reaches
the board at ``192.168.4.1``: its WebREPL, or a page an app serves. The
hotspot is the board's alone: it doesn't pass on the internet.

The board stays on its own Wi-Fi network meanwhile, where the chip can run
both at once (every ESP32 can), and the hotspot shares that network's
channel. The card says whether it stayed. Turn the hotspot off and every
phone or computer on it drops.

The name is the board's until you give it another on the card, and the
password is made the first time the hotspot starts. Both are kept by
``wifi_manager`` with the board's Wi-Fi networks, so a phone that joined once
joins again after a restart. It keeps running across a restart too: the
setting is kept by `applibs.app.services`.
"""

import sys

from . import services
from ._board import _has_role


def _wifi_manager():
    try:
        import wifi_manager
    except ImportError:
        return None
    return wifi_manager if hasattr(wifi_manager, "start_hotspot") else None


def _has_access_point():
    """Whether the board can run an access point."""
    if not _has_role("wlan"):
        return False
    try:
        if sys.implementation.name == "circuitpython":
            import wifi

            return hasattr(wifi.radio, "start_ap")
        import network
    except ImportError:
        return False
    return hasattr(network, "AP_IF")


class Hotspot(services.Service):
    """The Share a hotspot service."""

    name = "hotspot"
    title = "Share a hotspot"
    page = "Network"
    about = "Run a Wi-Fi network of the board's own, for a phone or computer to join and reach the board."
    defaults = {"on": False}
    #: The board's address on the hotspot while it runs.
    address = None

    @classmethod
    def available(cls):
        return _wifi_manager() is not None and _has_access_point()

    def start(self):
        if not _has_role("wlan"):
            raise OSError("This board has no Wi-Fi radio")
        services.Service.start(self)
        try:
            self.address = _wifi_manager().start_hotspot()
        except Exception as exc:  # noqa: BLE001 - the firmware's reason, as the switch shows it
            raise OSError("The hotspot didn't start: %s" % (exc,))
        self.tell("on", self.address)

    def stop(self):
        was = self.running
        services.Service.stop(self)
        if was:
            wm = _wifi_manager()
            if wm is not None:
                try:
                    wm.stop_hotspot()
                except Exception as exc:  # noqa: BLE001 - it's off as far as anyone can tell
                    print("applibs.app.hotspot: couldn't stop the access point: %s" % exc)

    def restart(self):
        """Start the hotspot again, with the name and password kept now."""
        wm = _wifi_manager()
        wm.stop_hotspot()
        self.address = wm.start_hotspot()
        self.tell("on", self.address)

    def status(self):
        """``wifi_manager.hotspot_status()``: on, address, joined, station."""
        return _wifi_manager().hotspot_status()


def details():
    """The hotspot's name and password, as phones see them, or None where
    the device can't share one."""
    wm = _wifi_manager()
    return wm.hotspot() if wm is not None else None


def keep(name, password):
    """Keep a new name and password, and start a running hotspot again with
    them. Returns what to tell the user."""
    wm = _wifi_manager()
    try:
        wm.set_hotspot(name=name, password=password)
    except ValueError as exc:
        return "Not saved: %s." % (exc,)
    except OSError as exc:
        return "Not saved: %s" % (exc,)
    svc = services.get("hotspot")
    if svc is None:
        return "Saved."
    try:
        svc.restart()
    except Exception as exc:  # noqa: BLE001
        return "Saved, but the hotspot didn't start again: %s" % (exc,)
    return "Saved. Phones on the hotspot join again with the new name and password."
