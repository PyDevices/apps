# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Fetch Object detection's model once, from Espressif's esp-vision.

``yolo11n_coco.espdl`` (YOLO11n at 160 x 160, the 80 COCO classes) comes from
a fixed commit, is checked against its SHA-256, and goes in the first
``models`` folder that takes a file (`appkit.places`): a USB drive's, the
card's, flash's, or the data root's. It is 2.8 MB, more than some boards have
free on flash, so the room is checked before a byte is fetched. The file takes
its name only once its bytes match, so a failed download leaves nothing behind.
"""

import hashlib
import os

NAME = "yolo11n_coco.espdl"
URL = (
    "https://raw.githubusercontent.com/espressif/esp-vision/bd16dbc8677f8d1e0ca7d489c5e6591e574f4f3a/"
    "models/espdet/yolo11n/espdet_yolo11n_160_160_coco.espdl"
)
SHA256 = "5978bf70d1464f09ad8f4907b4c59178482c780e7e30a1b3ce0a7d405a5eb62f"
#: How much there is to fetch, for the screen and the room check.
BYTES = 2861408
SPARE = 64 * 1024  # left free on the filesystem once the model is in


def free(folder):
    """Bytes free on *folder*'s filesystem, or None where that can't be read."""
    try:
        st = os.statvfs(folder)
    except (AttributeError, OSError):
        return None
    return st[0] * st[4]


def room_text(folder, have):
    """Why the model can't go in *folder*, which has *have* bytes free."""
    return "The model is %d KB and %s has %d KB free. Put in a USB drive or an SD card, or make room, then open the app again." % (
        BYTES // 1024,
        folder,
        have // 1024,
    )


def _http_get(url, write):
    """Stream *url* into *write*; the HTTP status."""
    from appkit import net

    r = net.requests().get(url, timeout=30)
    try:
        if r.status_code == 200:
            if hasattr(r, "iter_content"):  # requests on a computer, adafruit_requests
                for chunk in r.iter_content(4096):
                    write(chunk)
            else:  # MicroPython's requests: the socket
                while True:
                    chunk = r.raw.read(4096)
                    if not chunk:
                        break
                    write(chunk)
        return r.status_code
    finally:
        r.close()


def fetch(folder, progress=None, get=None):
    """Download the model into *folder* and return its path.

    Args:
        folder (str): Where the file goes.
        progress: ``progress(done, total)`` in bytes, after each piece. It
            runs on the thread that fetches.
        get: ``get(url, write)`` streams the body into ``write`` and returns
            the HTTP status; by default ``requests`` through `appkit.net`.

    Raises:
        OSError: No room, no network, an HTTP error, or the wrong bytes.
        ImportError: No HTTP client; the message says how to get one.
    """
    have = free(folder)
    if have is not None and have < BYTES + SPARE:
        raise OSError(room_text(folder, have))
    path = folder + "/" + NAME
    part = path + ".part"
    digest = hashlib.sha256()
    done = [0]
    try:
        with open(part, "wb") as f:

            def write(chunk):
                digest.update(chunk)
                f.write(chunk)
                done[0] += len(chunk)
                if progress is not None:
                    progress(done[0], BYTES)

            status = (get or _http_get)(URL, write)
        if status != 200:
            raise OSError("HTTP %s from %s" % (status, URL))
        got = "".join("%02x" % b for b in digest.digest())
        if got != SHA256:
            raise OSError("%s is not the detection model: its SHA-256 is %s" % (URL, got))
        try:
            os.remove(path)
        except OSError:
            pass
        os.rename(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return path
