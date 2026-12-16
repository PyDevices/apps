# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Receive files: a phone or computer sends files to the board over Bluetooth.

Turn it on in Settings, on the Bluetooth page (it's off until you do). The
board then takes the files a paired phone shares to it from its share menu,
or a Windows PC sends with Send to > Bluetooth device, as another phone
would, and saves each one in the ``received`` folder (`applibs.app.places`): the
card's when one is mounted, else ``/received`` on flash. While a file comes
in, and for a few seconds after it's saved, the bar shows its name, whatever
app is open. It keeps running across a restart: the setting is kept by
`applibs.app.services`.

It's btclassic's ``ObjectPush`` on the board's one radio, beside the
Bluetooth speaker and its calls and texts: turning either off leaves the
other running, and the last one off turns the radio off if it was off
before. Turn Receive files off and the board stops offering Object Push, so
a phone or PC that sends is turned away.

A file is held in memory until it has all come, so one larger than
`MAX_BYTES`, or than a third of the free heap when the service started,
isn't kept: the bar says it was too big.
"""

import gc
import os

from multimer import ticks_diff, ticks_ms

from applibs.app import places, services

TICK_MS = 200  # how often it looks for a file
#: The most of a received file it writes to the filesystem per tick, in
#: milliseconds, so a big file doesn't stall the app on screen.
WRITE_MS = 40
CHUNK = 8192  # bytes per write
#: How long the bar shows a file's name after it's saved, in milliseconds.
SHOW_MS = 8000
#: The largest file it takes, in bytes, and the least it asks for when the
#: heap is short.
MAX_BYTES = 4 * 1024 * 1024
MIN_BYTES = 64 * 1024
#: The kind of file, as `applibs.app.places` names its folder.
KIND = "received"
#: The radio, as `services.take_radio` counts its users.
RADIO = "bluetooth"
#: Characters a FAT card won't take in a name.
_BAD = '<>:"|?*'


def _max_bytes():
    try:
        free = gc.mem_free()
    except AttributeError:  # CPython
        return MAX_BYTES
    return max(MIN_BYTES, min(MAX_BYTES, free // 3))


def safe_name(name):
    """A sender's file name as one that can be saved here: no folders, none
    of the characters a FAT card refuses, no leading dot. ``"received"``
    when nothing is left."""
    name = name.replace("\\", "/").split("/")[-1]
    out = "".join("_" if c in _BAD or ord(c) < 32 else c for c in name)
    return out.strip(" .") or "received"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def free_path(folder, name):
    """``folder/name``, or ``folder/name (2).ext`` and up when that's taken:
    a file sent twice is kept twice."""
    path = folder + "/" + name
    if not _exists(path):
        return path
    dot = name.rfind(".")
    base, ext = (name[:dot], name[dot:]) if dot > 0 else (name, "")
    n = 2
    while True:
        path = "%s/%s (%d)%s" % (folder, base, n, ext)
        if not _exists(path):
            return path
        n += 1


def _object_push(bits, bt):
    # Ending a second Object Push would stop Receive files listening.
    receiver = services.get("btfiles")
    if receiver is not None and receiver.push is not None:
        return receiver.push, False
    return bits.ObjectPush(bt, max_bytes=_max_bytes()), True


def pull_card(addr):
    """Ask a paired device for its owner's contact card. Return the saved path.

    Object Push can request only this file. A phone may decline to share it.
    """
    try:
        import btclassic
    except ImportError:
        raise OSError("This board has no Bluetooth Classic")
    bt = btclassic.Bluetooth()
    was_on = bt.active()
    services.take_radio(RADIO, "pull_card", was_on)
    try:
        push, own = _object_push(btclassic, bt)
        try:
            card = push.pull(addr=addr, timeout=5000)
            # On some radios taking the card clears the truncation flag.
            if push.truncated or not card or card[-32:].rstrip()[-9:].upper() != b"END:VCARD":
                raise OSError("No complete contact card received")
        finally:
            if own:
                push.deinit()
    finally:
        if services.give_radio(RADIO, "pull_card", was_on):
            bt.active(False)
    path = free_path(places.write_folder(KIND), "contact.vcf")
    f = open(path, "wb")
    try:
        with f:
            if f.write(card) != len(card):
                raise OSError("Not enough space for the contact card")
    except OSError:
        os.remove(path)
        raise
    return path


class FileReceiver(services.Service):
    """The Receive files service. `services` makes and starts it.

    What it tells its listeners (`listen`): ``("receiving", True)`` when a
    file starts to come and ``("receiving", False)`` when it stops,
    ``("saved", path)`` once a file is on the filesystem, and ``("failed",
    (name, why))`` for one it couldn't keep.

    Args:
        app: what its timers run on (``launcher.app``).
        settings (dict): ``on``.
        bits: stands in for ``btclassic``; the real one when None.
    """

    name = "btfiles"
    title = "Receive files"
    page = "Bluetooth"
    defaults = {"on": False}
    about = ("A paired phone or computer can send files to the board over Bluetooth, as to another phone. "
             "They're saved in the received folder, on the card if there is one.")

    @classmethod
    def available(cls):
        try:
            import btclassic
        except ImportError:
            return False
        return hasattr(btclassic, "ObjectPush")

    def __init__(self, app, settings, bits=None):
        services.Service.__init__(self, app, settings)
        self.bits = bits
        self.bt = None
        self.push = None
        self.was_on = True
        #: How many files it has saved since it started.
        self.saved = 0
        #: ``(name, path, why, when)`` for the last file: *path* once saved,
        #: else *why* it wasn't.
        self.last = None
        self._saving = None  # [file, data, written, path, name] while one is written
        self._incoming = False

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        bits = self.bits
        if bits is None:
            try:
                import btclassic as bits
            except ImportError:
                raise OSError("Receive files needs a firmware with btclassic")
            self.bits = bits
        self.bt = bits.Bluetooth()
        self.was_on = self.bt.active()
        services.take_radio(RADIO, self.name, self.was_on)
        # Making one on a firmware built without Object Push raises OSError,
        # which Settings shows under the switch.
        self.push = bits.ObjectPush(self.bt, max_bytes=_max_bytes())
        self.push.listen()
        self.every(TICK_MS, self._tick)
        print("btfiles: on, as %s" % self.bt.config("name"))

    def stop(self):
        push = self.push
        self.push = None
        if push is not None:
            try:
                push.listen(False)
            finally:
                push.deinit()
        self._abandon()
        self._incoming = False
        if services.give_radio(RADIO, self.name, self.was_on) and self.bt is not None:
            self.bt.active(False)
        services.Service.stop(self)
        print("btfiles: off")

    # -- what comes in -------------------------------------------------------

    def _tick(self, t=None):
        push = self.push
        if push is None:
            return  # fired as it stopped
        if self._saving is not None:
            self._write()
            return
        push.changes()
        incoming = bool(push.receiving)
        if incoming != self._incoming:
            self._incoming = incoming
            self.tell("receiving", incoming)
        # Read before taking it: taking it clears the flag for the next.
        cut = push.truncated
        item = push.received()
        if item is not None:
            self._begin(item, cut)

    def _begin(self, item, cut):
        name, kind, data = item
        name = safe_name(name)
        if cut:
            self._done(name, None, "too big")
            return
        try:
            folder = places.write_folder(KIND)
            path = free_path(folder, name)
            f = open(path, "wb")
        except OSError as e:
            self._done(name, None, "nowhere to save it (%s)" % e)
            return
        self._saving = [f, memoryview(data), 0, path, name]
        self._write()

    def _write(self):
        saving = self._saving
        f, data, at, path, name = saving
        began = ticks_ms()
        try:
            while at < len(data) and ticks_diff(ticks_ms(), began) < WRITE_MS:
                f.write(data[at:at + CHUNK])
                at += CHUNK
        except OSError as e:
            self._abandon()
            self._done(name, None, "couldn't save it (%s)" % e)
            return
        saving[2] = at
        if at < len(data):
            return
        f.close()
        self._saving = None
        self._done(name, path, None)

    def _abandon(self):
        # A file half written is taken off the filesystem.
        saving = self._saving
        self._saving = None
        if saving is None:
            return
        try:
            saving[0].close()
            os.remove(saving[3])
        except OSError:
            pass

    def _done(self, name, path, why):
        self.last = (name, path, why, ticks_ms())
        if path is not None:
            self.saved += 1
            print("btfiles: saved %s" % path)
            self.tell("saved", path)
        else:
            print("btfiles: didn't keep %s: %s" % (name, why))
            self.tell("failed", (name, why))

    # -- what the bar shows --------------------------------------------------

    def notice(self):
        """``(icon, text)`` for the bar: the file coming in, then its name
        for `SHOW_MS` once it's saved, or why it wasn't. None otherwise."""
        if self._saving is not None:
            return "downloading", self._saving[4]
        if self._incoming:
            return "downloading", "Receiving a file"
        last = self.last
        if last is None or ticks_diff(ticks_ms(), last[3]) >= SHOW_MS:
            return None
        if last[1] is not None:
            return "download_done", last[0]
        return "error", "%s: %s" % (last[0], last[2])
