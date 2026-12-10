# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Fetch Wake word's model once, from ESPHome's micro-wake-word-models.

``hey_jarvis.tflite`` and its manifest ``hey_jarvis.json`` (Apache-2.0, by
Kevin Ahrendt) come from a fixed commit, are checked against their SHA-256,
and go in the first ``models`` folder that takes a file (`applibs.app.places`):
the card's, flash's, or the data root's on a computer. The manifest goes
last, so a folder with the manifest has the model too. A file takes its name
only once its bytes match, so a failed download leaves nothing behind.
"""

import hashlib
import os

BASE = "https://raw.githubusercontent.com/esphome/micro-wake-word-models/40ff33f57f8fc6ad71a75ef085abbf742495b225/models/v2/"
#: ``(name, SHA-256, size in bytes)``, in the order they're fetched.
FILES = (
    ("hey_jarvis.tflite", "21a7976add39ee24ec96c63d96b7aaa18e24d1d9824b963e451da8feb4b78b77", 52272),
    ("hey_jarvis.json", "b153867d818675d8abcc9dace474afe7f83551ae0d5a9b1d71a98681320185af", 388),
)
#: How much there is to fetch, for the screen.
BYTES = sum(size for _, _, size in FILES)


def _http_get(url, write):
    """Stream *url* into *write*; the HTTP status."""
    from applibs.app import net

    r = net.requests().get(url, timeout=30)
    try:
        if r.status_code == 200:
            if hasattr(r, "iter_content"):  # requests on a computer, adafruit_requests
                for chunk in r.iter_content(4096):
                    write(chunk)
            else:  # MicroPython's requests: the socket
                while True:
                    chunk = r.raw.read(1024)
                    if not chunk:
                        break
                    write(chunk)
        return r.status_code
    finally:
        r.close()


def fetch(folder, base=BASE, get=None):
    """Download the model into *folder* and return the manifest's path.

    Args:
        folder (str): Where the files go.
        base (str): The URL the file names are added to.
        get: ``get(url, write)`` streams the body into ``write`` and returns
            the HTTP status; by default ``requests`` through `applibs.app.net`.

    Raises:
        OSError: No network, an HTTP error, or the wrong bytes.
        ImportError: No HTTP client; the message says how to get one.
    """
    path = None
    for name, sha256, _ in FILES:
        path = folder + "/" + name
        part = path + ".part"
        digest = hashlib.sha256()
        try:
            with open(part, "wb") as f:

                def write(chunk):
                    digest.update(chunk)
                    f.write(chunk)

                status = (get or _http_get)(base + name, write)
            if status != 200:
                raise OSError("HTTP %s from %s" % (status, base + name))
            got = "".join("%02x" % b for b in digest.digest())
            if got != sha256:
                raise OSError("%s is not the wake word model: its SHA-256 is %s" % (base + name, got))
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
