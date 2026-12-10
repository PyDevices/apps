# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Mount a board's SD card or USB flash drive from the picker, under Storage.

On a board, the places `applibs.app.places` keeps files in are listed as
endpointkit ``storage`` endpoints: flash, which is always there, the SD card
when the board config has one, and a USB flash drive while one is plugged
into a running host port::

    from applibs.app import storage

    storage.register()
    endpointkit.select("storage", ["place:card", "place:drive"])  # /sd and /usb, writable

Choosing the card or the drive mounts it, writable, through `places`, so
`places.write_folder` puts new files there first; letting go unmounts it.
A mount something else made (an app's `places.hold`) is shown as connected
and left alone. The card takes the resource ``"sd.0"``: the board can't hand
the card to a computer as a USB drive while it has it mounted, and a picker
asks first.

The drive here is the filesystem at ``/usb``. ``usbdev.host.endpoints`` also
lists the drive under ``storage``, by its own name, as a USB device a program
opens itself.
"""

import os

import endpointkit

from . import places

#: How often, in milliseconds, `poll` looks for a card or drive coming or going.
RESCAN_MS = 2000

try:
    from time import ticks_diff as _ticks_diff
    from time import ticks_ms as _ticks_ms
except ImportError:  # CPython, for the desktop checks
    import time

    def _ticks_ms():
        return int(time.monotonic() * 1000)

    def _ticks_diff(a, b):
        return a - b


def _mounted(path):
    try:
        os.stat(path)
    except OSError:
        return False
    return True


class Places(endpointkit.Provider):
    """A board's flash, SD card and USB flash drive, under ``storage``.

    Args:
        card (bool): list the SD card; the board config's ``sdcard`` decides when None.
        drive (callable): True while a USB flash drive is plugged in; when
            None, one is looked for on a running host port.
    """

    kind = "storage"
    name = "place"

    def __init__(self, card=None, drive=None, rescan_ms=None):
        endpointkit.Provider.__init__(self)
        self.card = _has_card() if card is None else card
        self.drive = drive if drive is not None else _drive_plugged
        self.rescan_ms = RESCAN_MS if rescan_ms is None else rescan_ms
        self.mounts = {}   # local id -> what places' mount gave back
        self._last = _ticks_ms()
        self._seen = None

    def scan(self):
        return self._list()

    def poll(self):
        if _ticks_diff(_ticks_ms(), self._last) < self.rescan_ms:
            return None
        self._last = _ticks_ms()
        before = self._seen
        if self._look() == before:
            return None
        return self._list(look=False)

    def _look(self):
        # What's there, as (card mounted, drive listed, drive mounted). Where
        # nothing is, /usb is a lookup in flash that takes milliseconds, so
        # it's looked at only while a drive is plugged in, mounted or was
        # there at the last look; the first look always checks.
        card = self.card and _mounted(places.SD)
        last = self._seen
        plugged = "drive" in self.mounts or self.drive()
        on = (last is None or last[2] or plugged) and _mounted(places.DRIVE)
        listed = on or plugged
        self._seen = (card, listed, on)
        return self._seen

    def _list(self, look=True):
        self._last = _ticks_ms()
        card, listed, on = self._look() if look else self._seen
        flash = places.flash_root() or "/"
        found = [self.endpoint("flash", "Flash", endpointkit.CONNECTED, {"path": flash})]
        if self.card:
            state = endpointkit.CONNECTED if card else endpointkit.AVAILABLE
            found.append(self.endpoint("card", "SD card", state, {"path": places.SD}, ("sd.0",)))
        if listed:
            state = endpointkit.CONNECTED if on else endpointkit.AVAILABLE
            found.append(self.endpoint("drive", "USB flash drive", state, {"path": places.DRIVE}))
        return found

    def apply(self, endpoint, chosen):
        local = endpoint.local_id
        if local == "flash":
            return
        if chosen:
            if local in self.mounts:
                return
            got = places.mount_card(write=True) if local == "card" else places.mount_drive(write=True)
            if got is False:
                if local == "card":
                    raise OSError("No SD card answered: the slot is empty, or the card can't be read.")
                raise OSError("No USB flash drive mounted: plug one in, with the host port running.")
            self.mounts[local] = got
        else:
            got = self.mounts.pop(local, None)
            if local == "card":
                places.unmount_card(got)
            else:
                places.unmount_drive(got)
        self._last -= self.rescan_ms  # the next poll shows it

    def stop(self):
        for local in list(self.mounts):
            got = self.mounts.pop(local)
            if local == "card":
                places.unmount_card(got)
            else:
                places.unmount_drive(got)


def _has_card():
    try:
        import board_peripherals
    except ImportError:
        return False
    return hasattr(board_peripherals, "sdcard")


_plugged = [None, False]   # the host's plug counters when last looked, and what was found
# The USB host modules, once looked for: [(usb.core, Drive)], or [None] where
# this firmware has no USB host. MicroPython keeps no record of a failed
# import, so each try searches the filesystem again, and where usb.core is
# there without the host it's compiled again too: on a classic ESP32 that
# held the interpreter for half a second at every rescan.
_host = []


def _host_modules():
    if not _host:
        try:
            import usb.core
            from usbdev.host.msc import Drive
        except ImportError:
            _host.append(None)
        else:
            _host.append((usb.core, Drive))
    return _host[0]


def _drive_plugged():
    """True when a USB flash drive is on a running host port. The port's
    devices are looked through again only when its plug counters move."""
    modules = _host_modules()
    if modules is None:
        return False
    core, Drive = modules
    running = getattr(core, "running", None)
    if running is None or not running():
        return False
    counters = core.counters() if hasattr(core, "counters") else None
    if counters is not None and counters == _plugged[0]:
        return _plugged[1]
    try:
        found = core.find(custom_match=Drive.match) is not None
    except OSError:
        found = False
    _plugged[0], _plugged[1] = counters, found
    return found


_provider = []


def register(registry=None):
    """List the board's places under ``storage``, once; later calls return the same provider.

    Returns:
        The `Places` provider, or None on a computer or in a browser, whose
        files live in the person's own folders.
    """
    if _provider:
        return _provider[0]
    if places.host() != "board":
        return None
    endpointkit.add_kind("storage", endpointkit.MANY, "Storage", "sd_card")
    reg = registry if registry is not None else endpointkit.registry
    _provider.append(reg.register(Places()))
    return _provider[0]
