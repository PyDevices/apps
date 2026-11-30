# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What the app keeps across a reboot, in ``settings.json`` in its data folder.

The MIDI channel, Bluetooth on or off and the device let in over it, the
VOLUME knob, and the bank file and slot last played. appkit gives each app a
data folder (``/data/fmsynth`` on a board, appkit's data root on a computer)
but no settings file, so this is a small JSON one there. A missing or
unreadable file means the defaults, with a line printed to say so.

Writes are held back: a change is written once it has stood for `SETTLE_MS`,
so turning the VOLUME knob through twenty notches writes the flash once, and
`flush` writes whatever is waiting when the app closes.
"""

import json

import time

if hasattr(time, "ticks_ms"):
    _ticks = time.ticks_ms
    _diff = time.ticks_diff
else:  # CPython

    def _ticks():
        return int(time.monotonic() * 1000)

    def _diff(a, b):
        return a - b


#: The file's name in the app's data folder.
FILE = "settings.json"
#: How long a change has to stand before it is written.
SETTLE_MS = 2000
#: What is kept, and what it is when nothing was.
DEFAULTS = {"channel": 0, "ble": False, "ble_peer": None, "volume": None, "bank": None, "slot": 0}


def _join(folder, name):
    return folder + name if folder.endswith("/") or folder.endswith("\\") else folder + "/" + name


class Settings:
    """``settings.json`` in *folder*, or nothing kept when *folder* is None.

    *ticks* stands in for the millisecond clock, for a test.
    """

    def __init__(self, folder, ticks=None):
        self.path = _join(folder, FILE) if folder else None
        self._ticks = ticks or _ticks
        self._saved = None
        self._pending = None
        self._since = 0
        #: How many times the file was written, for a test or a bench script.
        self.writes = 0

    def load(self):
        """The kept settings over the defaults: a new dict every call."""
        values = dict(DEFAULTS)
        if self.path is None:
            return values
        try:
            saved = self._read(self.path)
        except OSError:
            try:
                # A reset between the two steps of a write leaves only this.
                saved = self._read(self.path + ".new")
            except (OSError, ValueError):
                print("fmsynth: no %s yet, starting from the defaults" % FILE)
                return values
        except ValueError as e:
            print("fmsynth: %s can't be read (%s), starting from the defaults" % (self.path, e))
            return values
        if not isinstance(saved, dict):
            print("fmsynth: %s holds no settings, starting from the defaults" % (self.path,))
            return values
        for key in DEFAULTS:
            if key in saved:
                values[key] = saved[key]
        self._saved = dict(values)
        return values

    @staticmethod
    def _read(path):
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8"))

    def update(self, values):
        """Note the settings as they are now; write them once they've stood
        for `SETTLE_MS`. Call it every few hundred milliseconds."""
        if self.path is None:
            return
        values = dict(values)
        if values == self._saved:
            self._pending = None
            return
        now = self._ticks()
        if values != self._pending:
            self._pending = values
            self._since = now
            return
        if _diff(now, self._since) >= SETTLE_MS:
            self._write(values)

    def flush(self, values=None):
        """Write what is waiting now, or *values* if they differ from the file."""
        if self.path is None:
            return
        if values is not None:
            values = dict(values)
            if values != self._saved:
                self._write(values)
        elif self._pending is not None:
            self._write(self._pending)

    def _write(self, values):
        import os

        # Written beside it first, so a reset mid-write leaves the old file.
        tmp = self.path + ".new"
        try:
            with open(tmp, "wb") as f:
                f.write(json.dumps(values).encode("utf-8"))
            try:
                os.remove(self.path)  # rename won't replace a file on Windows
            except OSError:
                pass
            os.rename(tmp, self.path)
        except OSError as e:
            print("fmsynth: settings not saved: %s" % (e,))
            self._pending = None
            return
        self._saved = values
        self._pending = None
        self.writes += 1
