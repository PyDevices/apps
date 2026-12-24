# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find and save the files a person brings or keeps: songs, photos, SoundFonts, models.

Ask by kind, such as ``"music"``, ``"photos"`` or ``"soundfonts"``, and the
answer is where that kind lives on this device. An app's own settings stay
in ``scope.data_dir``; this is for the files a person puts in and takes out.

On a board, each kind has one folder name in every place, looked at in this
order. For ``music``:

======================  =========================================
a USB flash drive       ``/usb/music``, while one is mounted
the SD card             ``/sd/music``
flash                   ``/music`` (``/flash/music`` on an STM32)
the data root           ``/data/music`` (``/flash/data/music`` on an STM32)
======================  =========================================

A board reads from all of them and writes to the first that takes a file.
`hold` mounts the drive and the card while an app, or a service, holds them.

On a computer, each kind lives in the person's own folders
(`applibs.app.userfolders` finds them where the system keeps them):

================  =============================================
``music``         Music
``photos``        Pictures/OmniPython
``videos``        Videos/OmniPython (Movies/OmniPython on macOS)
anything else     Documents/OmniPython/<kind>
================  =============================================

A computer also reads, but never writes, the folders apps used before:
the data root's ``<kind>`` folder, and ``~/music``, ``~/midi`` and
``~/soundfonts``. Files left there keep working; new ones go to the folder
above.

In a browser page the files live in the page's own filesystem:
``/<kind>``, then ``/data/<kind>``.

`where_text` and `shown` give the answer as a person on this device would
type it, so a computer never shows ``/sd/music``.

Example:
    Mount the drive and card while the app is open, then save and list::

        places.hold(scope, write=True)
        folder = places.write_folder("photos")
        songs = places.files("music", (".mp3",))
        print("Put songs in", places.where_text("music"))
"""

import errno
import os
import sys

from . import data, userfolders

#: Where the SD card is mounted.
SD = "/sd"
#: Where a USB flash drive is mounted.
DRIVE = "/usb"

DIR_MODE = 0x4000  # S_IFDIR, in os.stat's mode on every interpreter
BROWSERS = ("webassembly", "emscripten", "wasi")

#: On a computer, each kind's user folder and the folder inside it. A kind not
#: here goes in Documents/OmniPython/<kind>.
COMPUTER = {
    "music": ("music", ""),
    "photos": ("pictures", "OmniPython"),
    "videos": ("videos", "OmniPython"),
}
#: A computer's older folders for a kind, under the home folder, still read.
OLD_HOME = {"music": "music", "midi": "midi", "soundfonts": "soundfonts"}


def host(platform=None):
    """``"board"``, ``"computer"`` or ``"browser"``: which table above applies."""
    if (platform or sys.platform) in BROWSERS:
        return "browser"
    return "computer" if data.desktop() else "board"


def flash_root(platform=None):
    """The top of flash: ``""`` (so ``/photos``), or ``/flash`` on an STM32,
    whose ``/`` only holds mounts."""
    return "/flash" if (platform or sys.platform) == "pyboard" else ""


def _home():
    getenv = getattr(os, "getenv", None)
    home = (getenv("USERPROFILE") or getenv("HOME")) if getenv is not None else None
    return home.replace("\\", "/") if home else None


def home_folder(name):
    """Kind *name*'s folder on a computer, where its new files go.

    Raises:
        OSError: the computer won't say where its user folders are.
    """
    base, inside = COMPUTER.get(name, ("documents", "OmniPython/" + name))
    folder = userfolders.folder(base)
    return folder + "/" + inside if inside else folder


def _same(a, b):
    if sys.platform in ("win32", "darwin"):  # their filesystems ignore case
        return a.lower() == b.lower()
    return a == b


def labelled(name):
    """``[(label, folder)]`` for kind *name*, in the order they're looked at.

    The label says which place it is: ``drive``, ``card``, ``flash`` or
    ``data`` on a board; ``flash`` and ``data`` in a browser; ``folder`` for
    a computer's own and ``old`` for one it used before.
    """
    where = host()
    in_data = data.join(data.root(), name).replace("\\", "/")
    if where == "browser":
        return [("flash", "/" + name), ("data", in_data)]
    if where == "board":
        out = [("drive", DRIVE + "/" + name)] if _exists(DRIVE) else []
        return out + [("card", SD + "/" + name), ("flash", flash_root() + "/" + name), ("data", in_data)]
    out = [("folder", home_folder(name))]
    old = [in_data]
    home = _home()
    if home and name in OLD_HOME:
        old.insert(0, home + "/" + OLD_HOME[name])
    for path in old:
        if _is_dir(path) and not any(_same(path, p) for _, p in out):
            out.append(("old", path))
    return out


def folders(name):
    """The folders a kind of file lives in, in the order they're looked at.

    Args:
        name: the kind, such as ``"photos"``.

    Returns:
        A board's drive (while one is mounted), card, flash and data root
        folders; a computer's own folder, then any older one that's there; a
        browser page's two.
    """
    return [path for _, path in labelled(name)]


def shown(path):
    """*path* as a person on this device writes it: with ``\\`` on Windows."""
    if sys.platform == "win32":
        return path.replace("/", "\\")
    return path


def where_text(name):
    """Where to put kind *name*, for a message.

    A computer's one folder (``C:\\Users\\ana\\Music``); a board's places,
    ``/sd/music, /music or /data/music``.
    """
    if host() == "computer":
        return shown(home_folder(name))
    places = folders(name)
    if len(places) == 1:
        return places[0]
    return ", ".join(places[:-1]) + " or " + places[-1]


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _is_dir(path):
    try:
        return bool(os.stat(path)[0] & DIR_MODE)
    except OSError:
        return False


def find(name, filename):
    """The first ``<folder>/<filename>`` that exists, or None."""
    for folder in folders(name):
        path = folder + "/" + filename
        if _exists(path):
            return path
    return None


def files(name, extensions, deep=False):
    """Every file of a kind, from all its folders.

    Args:
        name: the kind, such as ``"music"``.
        extensions: a tuple of lowercase endings with the dot, ``(".mp3",)``.
        deep: look in the folders under them too.

    Returns:
        Full paths, folder by folder in `folders` order, each in name order.
    """
    found = []
    for folder in folders(name):
        found.extend(_scan(folder, extensions, deep))
    return found


def _scan(folder, extensions, deep):
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    found = []
    for n in names:
        path = folder + "/" + n
        if deep and _is_dir(path):
            found.extend(_scan(path, extensions, deep))
        else:
            low = n.lower()
            for ext in extensions:  # MicroPython's endswith takes no tuple
                if low.endswith(ext):
                    found.append(path)
                    break
    return found


def write_folder(name):
    """The first folder a file of this kind can be written in, made if missing.

    On a board that's the drive's or the card's when one is mounted and
    writable, else flash's, else the data root's. On a computer it's the
    folder `home_folder` names: an older folder is only read.

    Raises:
        OSError: none of them takes a file.
    """
    tried = []
    for label, folder in labelled(name):
        if label == "old":
            continue
        # Never make /sd or /usb itself: with nothing mounted, it would be a folder on flash.
        if label == "card" and not _exists(SD):
            continue
        try:
            data.makedirs(folder)
            probe = folder + "/.write-test"
            with open(probe, "wb") as f:
                f.write(b"\n")
            os.remove(probe)
            return folder
        except OSError as e:
            tried.append("%s (%s)" % (shown(folder), e))
    raise OSError("nowhere to write %s: %s" % (name, "; ".join(tried) or "no folders"))


# What a card that never finishes init comes back as: FatFs's "not ready" is
# errno 16 (EBUSY) on MicroPython's ESP32 port, and a timeout 110 or 116.
_NO_CARD_ERRNOS = (16, 110, 116)


def _card_failure(e):
    """The message for a card that wouldn't mount: "no card" when none answered."""
    code = e.args[0] if isinstance(e, OSError) and e.args else None
    if code in _NO_CARD_ERRNOS:
        return "No SD card answered: the slot is empty, or the card can't be read."
    return "SD card didn't mount: %s" % e


def _card_unavailable(e):
    """The message for a board whose ``sdcard()`` raised.

    A P4 board's slot takes one card object at a time and says EBUSY while an
    earlier one holds it; that's a card in use, not a missing one.
    """
    if isinstance(e, OSError) and e.args and e.args[0] == errno.EBUSY:
        return "the SD card is in use by another program: %s" % (e.args[1] if len(e.args) > 1 else e)
    return "no SD card: %s" % (e,)


def mount_card(write=False):
    """Mount the SD card at `SD`.

    Returns:
        The card, to pass to `unmount_card`; True when something else already
        has it mounted; False when there's no card (the board has no
        ``sdcard`` role, or the card won't mount), while the card is shared
        over USB as a drive (`card_shared`), and on a computer or in a browser.
    """
    if host() != "board":
        return False
    if _exists(SD):
        return True  # someone else's mount: leave it
    if card_shared():
        print("the SD card is shared over USB as a drive: the board stays off it")
        return False
    try:
        import board_peripherals as bp

        card = bp.sdcard()
    except Exception as e:  # noqa: BLE001 - no card role or no card: flash and data still work
        print(_card_unavailable(e))
        return False
    try:
        os.mount(card, SD, readonly=not write)
    except Exception as e:  # noqa: BLE001
        print(_card_failure(e))
        try:
            _release(card)
        except Exception:  # noqa: BLE001
            pass
        return False
    return card


def card_shared():
    """True while the card is handed over USB as a drive (``storage.out``'s
    "SD card, as a drive"), to a computer or a TV. The board doesn't mount it
    then, even read-only: the other side owns the filesystem until sharing
    stops, and `mount_card` answers as if there were no card."""
    try:
        import endpointkit
    except ImportError:
        return False
    if "storage.out" not in endpointkit.kinds():
        return False
    for ep in endpointkit.selected("storage.out"):
        if "sd.0" in ep.resources and getattr(ep.provider, "mode", None) == ep.local_id:
            return True
    return False


def _release(card):
    # machine.SDCard (ESP32) and the USB drive a board config may hand back
    # free their host with deinit. micropython-lib's SPI sdcard.SDCard has
    # none: it holds only an SPI bus and a chip select, which the board
    # config made and may share with the display, so there's nothing of its
    # own to free.
    deinit = getattr(card, "deinit", None)
    if deinit is not None:
        deinit()


def unmount_card(card):
    """Undo `mount_card`; a mount that wasn't ours is left alone."""
    if card in (True, False, None):
        return
    try:
        os.umount(SD)
    finally:
        _release(card)


def hold_card(scope, write=False):
    """Mount the card alone while *scope*'s app is open; returns what
    `mount_card` did. `hold` mounts a USB drive too."""
    card = mount_card(write)
    scope.on_close(lambda: unmount_card(card))
    return card


def mount_drive(write=False):
    """Mount a USB flash drive at `DRIVE`, through ``usbdev.host.msc``.

    Only where the board's USB host port is running already (applibs.app's Shell
    starts it where automatic startup is allowed and no USB host is using
    the same controller).

    Returns:
        The drive, to pass to `unmount_drive`; True when something else
        already has one mounted there; False when there's none: no USB host
        in this firmware, the host isn't running, ``usbdev-host-msc`` isn't
        installed, nothing is plugged in, or it won't mount.
    """
    if host() != "board":
        return False
    if _exists(DRIVE):
        return True
    try:
        import usb.core
        from usbdev.host.msc import Drive
    except ImportError:
        return False
    running = getattr(usb.core, "running", None)
    if running is None or not running():
        return False
    try:
        dev = usb.core.find(custom_match=Drive.match)
        if dev is None:
            return False
        drive = Drive(dev)
    except Exception as e:  # noqa: BLE001
        print("USB drive didn't answer:", e)
        return False
    try:
        os.mount(drive, DRIVE, readonly=not write)
    except Exception as e:  # noqa: BLE001
        print("USB drive didn't mount:", e)
        return False
    return drive


def unmount_drive(drive):
    """Undo `mount_drive`; a mount that wasn't ours is left alone."""
    if drive in (True, False, None):
        return
    os.umount(DRIVE)


def _is_usb_card(card):
    # A board with no card slot may hand its USB drive back as the card (the
    # GIGA's config does): it's at /sd already, so it isn't mounted twice.
    return card not in (True, False, None) and "usb" in type(card).__name__.lower()


def mount(write=False):
    """Mount the SD card and a USB flash drive, each when there is one.

    Returns:
        ``(card, drive)``, what `unmount` takes.
    """
    card = mount_card(write)
    drive = False if _is_usb_card(card) else mount_drive(write)
    return (card, drive)


def unmount(mounted):
    """Undo `mount`."""
    card, drive = mounted
    try:
        unmount_drive(drive)
    finally:
        unmount_card(card)


# The mount `hold` shares: [card, drive, write, {id(owner): (owner, write, on_remount)}].
_held = None


def _ours(thing):
    return thing not in (True, False, None)


def hold(owner, write=False, on_remount=None):
    """Mount the card and a USB drive while *owner* holds them.

    Holders share one mount, which stays until the last lets go. An app's
    scope lets go when the app closes; anything else that holds, such as a
    service that keeps a file open across apps, calls `release`. A card or
    drive that wasn't there for the first holder is looked for again for the
    next.

    A holder that asks for *write* while the shared mount is read-only gets
    it mounted again, writable, and every other holder's *on_remount* is
    called: files they had open there were closed by that.

    Args:
        owner: an app's scope, or any object that calls `release` itself.
        write: mount writable.
        on_remount: called with no arguments when the mount is made again.

    Returns:
        What `mount` did: ``(card, drive)``.
    """
    global _held
    key = id(owner)
    if _held is None:
        card, drive = mount(write)
        _held = [card, drive, write, {}]
    else:
        if write and not _held[2] and (_ours(_held[0]) or _ours(_held[1])):
            _remount(key)
        _held[2] = _held[2] or write
        if not _held[0]:
            _held[0] = mount_card(_held[2])
        if not _held[1] and not _is_usb_card(_held[0]):
            _held[1] = mount_drive(_held[2])
    first = key not in _held[3]
    _held[3][key] = (owner, write, on_remount)
    on_close = getattr(owner, "on_close", None)
    if first and on_close is not None:
        on_close(lambda: release(owner))
    return (_held[0], _held[1])


def _remount(joining):
    unmount((_held[0], _held[1]))
    _held[0] = mount_card(True)
    _held[1] = False if _is_usb_card(_held[0]) else mount_drive(True)
    _held[2] = True
    for key, (owner, write, on_remount) in list(_held[3].items()):
        if key != joining and on_remount is not None:
            on_remount()


def release(owner):
    """Let go of what `hold` mounted for *owner*; the last holder unmounts it.

    When the holders left all asked for read-only, a mount made writable for
    the one leaving is made read-only again, and their *on_remount* is called:
    nothing stays writable for a holder that's gone.
    """
    global _held
    if _held is None or _held[3].pop(id(owner), None) is None:
        return
    if not _held[3]:
        mounted = (_held[0], _held[1])
        _held = None
        unmount(mounted)
        return
    if _held[2] and not any(w for _, w, _ in _held[3].values()) and (_ours(_held[0]) or _ours(_held[1])):
        unmount((_held[0], _held[1]))
        _held[0] = mount_card(False)
        _held[1] = False if _is_usb_card(_held[0]) else mount_drive(False)
        _held[2] = False
        for owner_, write, on_remount in list(_held[3].values()):
            if on_remount is not None:
                on_remount()


def holders():
    """How many hold the shared mount now."""
    return 0 if _held is None else len(_held[3])
