# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""REPL and files over Bluetooth: reach the board with no network or cable.

Turn it on in Settings, on its Bluetooth page (it's off until you do). The
board then advertises under its name, and a computer reaches its REPL and
its files over Bluetooth LE, behind the WebREPL password::

    mcuctl -d ble://omnipython-a1b2c3 ls /
    mcuctl -d ble://omnipython-a1b2c3 exec "print(1 + 1)"

CircuitPython's file-transfer apps and Code with Mu's Bluetooth link speak
the same file service. It keeps running across a restart until it's turned
off: the setting is kept by `applibs.app.services`.

It's ``bledev.repl`` and ``bledev.filetransfer``, which hold the board's
Bluetooth LE services while they run: the board can't be a Bluetooth
keyboard, mouse or gamepad (``endpointkit.providers.btdevice``) or offer Wi-Fi setup over
Bluetooth at the same time. Turning this on while the board is one of those
says so and stays off. Like WebREPL, the link isn't encrypted.
"""

import sys

from applibs.app import services
from applibs.app._board import _has_role


def _hid_in_use():
    """True while the board is a Bluetooth LE keyboard, mouse or gamepad."""
    btdevice = sys.modules.get("endpointkit.providers.btdevice")
    in_use = getattr(btdevice, "ble_in_use", None)  # a btdevice without it is Classic only
    return in_use is not None and in_use()


class BleRepl(services.Service):
    """The REPL and files over Bluetooth LE, while it's on.

    Attributes:
        server: the running ``bledev.repl`` server, or None.
    """

    name = "blerepl"
    title = "REPL and files over Bluetooth"
    page = "Bluetooth"
    defaults = {"on": False}
    about = "Reach this board's REPL and files over Bluetooth, with mcuctl or a file app, behind the WebREPL password."

    @classmethod
    def available(cls):
        if sys.implementation.name != "micropython" or not _has_role("ble"):
            return False
        try:
            import bluetooth  # noqa: F401
            import bledev.filetransfer  # noqa: F401
        except ImportError:
            return False
        return True

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        self.server = None

    def start(self):
        if not _has_role("ble"):
            raise OSError("This board has no Bluetooth LE radio")
        if _hid_in_use():
            raise OSError("The board is a Bluetooth keyboard, mouse or gamepad now: let that go first")
        improv = sys.modules.get("applibs.bt.improv")
        if improv is not None:
            improv.stop()  # Wi-Fi setup over Bluetooth gives the radio up
        from bledev import filetransfer

        try:
            self.server = filetransfer.start()
        except ValueError:
            raise OSError("Set a WebREPL password first: it's this one's too") from None
        services.Service.start(self)

    def stop(self):
        services.Service.stop(self)
        if self.server is not None:
            from bledev import filetransfer

            filetransfer.stop()
            self.server = None
