# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""How each Link mode is set up: which side it is, the names it goes by, and
where it finds the other side.

The Link modes (Doorbell, Baby monitor, Walkie-talkie, Hands free, Video
doorbell, Videophone and Surveillance camera) each run on two devices that
find each other on the network. You set each device up in Settings, on the
Link page, and the app reads what you chose as it opens::

    from applibs.app import linkapps

    setup = linkapps.config("medialink_doorbell")
    setup["side"]       # "door" or "house"
    setup["peer_address"]  # ("192.168.1.20", 47820), or None to search

What you choose is kept in the app's ``config.json`` in the data root
(``/data/medialink_doorbell/config.json`` on a board), and only what differs
from the defaults here. An address is kept as you typed it and handed to the
app as ``(host, port)``. A password, which only Walkie-talkie takes, is kept
there too, on the device and nowhere else.
"""

import json

from . import data

# Finders waiting for a search to finish or still restoring Wi-Fi. Link's
# modules are unloaded between modes, so keep these here until cleanup finishes.
_closing_finders = []

#: What a field holds, by kind: "side" is one of a few ``(value, label)``
#: pairs, "name" a name on the network, "address" an address to skip the
#: search, "port" a network port, "pin" a button's GPIO or blank, "number" a
#: whole number in a range, "text" a file or folder name or blank, and
#: "password" a password or blank.
KINDS = ("side", "name", "address", "port", "pin", "number", "text", "password")

NAME_MAX = 32  # an mDNS label is 63 bytes at most; a name a person reads stays shorter
PASSWORD_MIN = 8  # WPA2's shortest
PASSWORD_MAX = 63

_SIZES = (("QVGA", "320 by 240"), ("VGA", "640 by 480"))
_CAMERA = (("camera", "The camera"), ("watcher", "Watching it"))


def _field(key, label, kind, default, extra=None):
    return {"key": key, "label": label, "kind": kind, "default": default, "extra": extra}


def _pictures(size):
    return [
        _field("pictures", "Pictures folder", "text", "",
               "A folder of JPEG files to send in place of a camera, or blank for the camera."),
        _field("size", "Picture size", "side", size, _SIZES),
        _field("fps", "Pictures a second", "number", 10, (1, 30)),
        _field("quality", "Picture quality", "number", 60, (1, 100)),
    ]


_PIN = _field("button_pin", "Button pin", "pin", None,
              "A board button's GPIO, pressed when low, or blank for the one on the screen.")

#: Every Link app: its title, the side's choices (or None where both sides
#: are alike), and its fields in the order Settings shows them.
APPS = {
    "medialink_doorbell": {
        "title": "Doorbell",
        "port": 47820,
        "fields": [
            _field("side", "This is", "side", "door", (("door", "The door"), ("house", "The house"))),
            _field("house", "House name", "name", "doorbell-house"),
            _field("peer_address", "House address", "address", None, "door"),
            _field("port", "Port", "port", 47820),
            _PIN,
        ],
    },
    "medialink_baby_monitor": {
        "title": "Baby monitor",
        "port": 47810,
        "fields": [
            _field("side", "This is", "side", "monitor", (("monitor", "The monitor"), ("listener", "The listener"))),
            _field("name", "Monitor name", "name", "baby-monitor"),
            _field("peer_address", "Monitor address", "address", None, "listener"),
            _field("port", "Port", "port", 47810),
        ],
    },
    "medialink_walkie_talkie": {
        "title": "Walkie-talkie",
        "port": 47800,
        "fields": [
            _field("name", "This one's name", "name", "walkie-1"),
            _field("peer", "The other's name", "name", "walkie-2"),
            _field("peer_address", "The other's address", "address", None),
            _field("port", "Port", "port", 47800),
            _PIN,
            _field("hotspot_password", "Hotspot password", "password", "",
                   "Set the same one on both to talk over a hotspot one of them starts, where the Wi-Fi is weak."),
        ],
    },
    "medialink_hands_free": {
        "title": "Hands free",
        "port": 47830,
        "fields": [
            _field("name", "This one's name", "name", "hands-free-1"),
            _field("peer", "The other's name", "name", "hands-free-2"),
            _field("peer_address", "The other's address", "address", None),
            _field("port", "Port", "port", 47830),
            _field("wake_word", "Wake word", "text", "",
                   "A wake word model's file, such as hey_jarvis.json, to start a turn only by name; blank for any voice."),
        ],
    },
    "medialink_video_doorbell": {
        "title": "Video doorbell",
        "port": 47840,
        "fields": [
            _field("side", "This is", "side", "door", (("door", "The door"), ("inside", "Inside"))),
            _field("door", "Door name", "name", "front-door"),
            _field("peer_address", "Door address", "address", None, "inside"),
            _field("port", "Port", "port", 47840),
            _PIN,
        ] + _pictures("VGA"),
    },
    "medialink_videophone": {
        "title": "Videophone",
        "port": 47850,
        "fields": [
            _field("name", "This one's name", "name", "phone-1"),
            _field("peer", "The other's name", "name", "phone-2"),
            _field("peer_address", "The other's address", "address", None),
            _field("port", "Port", "port", 47850),
            _PIN,
        ] + _pictures("QVGA"),
    },
    "medialink_surveillance_camera": {
        "title": "Surveillance camera",
        "port": 47860,
        "fields": [
            _field("side", "This is", "side", "camera", _CAMERA),
            _field("camera", "Camera name", "name", "porch-camera"),
            _field("peer_address", "Camera address", "address", None, "watcher"),
            _field("port", "Port", "port", 47860),
        ] + _pictures("VGA"),
    },
}


#: The persistent service switch for each mode, in status bar order.
LISTENERS = {
    "medialink_doorbell": "doorbell",
    "medialink_baby_monitor": "babymonitor",
    "medialink_walkie_talkie": "walkietalkie",
    "medialink_hands_free": "handsfree",
    "medialink_video_doorbell": "videodoorbell",
    "medialink_videophone": "videophone",
    "medialink_surveillance_camera": "surveillance",
}


def fields(app):
    """App *app*'s fields, as Settings shows them: dicts with ``key``,
    ``label``, ``kind``, ``default`` and ``extra`` (a side's choices, a
    number's range, an address's side, or a line on what it's for)."""
    return APPS[app]["fields"]


def title(app):
    """The title of the Link mode configured under *app*."""
    return APPS[app]["title"]


def defaults(app):
    """*app*'s settings when nothing is saved."""
    return {f["key"]: f["default"] for f in fields(app)}


def _path(app):
    return data.join(data.root(), app, "config.json")


def _read(app):
    try:
        with open(_path(app), "rb") as f:
            saved = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def saved(app):
    """*app*'s settings as kept: the defaults, then what was saved, each as
    it's typed (an address as text)."""
    out = defaults(app)
    for key, value in _read(app).items():
        if key in out:
            out[key] = value
    return out


def address(text, port):
    """``(host, port)`` from an address typed as ``host`` or ``host:port``,
    *port* when it names none; None for blank. Raises ValueError for one
    that isn't."""
    text = (text or "").strip()
    if not text:
        return None
    host, sep, tail = text.rpartition(":")
    if not sep:
        host, tail = text, ""
    if not host or " " in host:
        raise ValueError("%r isn't an address: type one such as 192.168.1.20" % (text,))
    if tail:
        port = check("port", tail)
    return (host, port)


def config(app):
    """*app*'s settings, ready to use: what `saved` holds, with the address
    as ``(host, port)`` or None to search, and blank text as None."""
    out = saved(app)
    try:
        out["peer_address"] = address(out.get("peer_address"), out["port"])
    except ValueError as exc:
        print("applibs.app.linkapps: %s's address is left out: %s" % (app, exc))
        out["peer_address"] = None
    for f in fields(app):
        if f["kind"] in ("text", "password") and not out[f["key"]]:
            out[f["key"]] = None
    return out


def check(kind, value, extra=None):
    """*value*, as typed into a field of *kind*, made ready to keep. Raises
    ValueError, saying why, for one that can't be."""
    if kind in ("port", "pin", "number"):
        if value is None or (isinstance(value, str) and not value.strip()):
            if kind == "pin":
                return None
            raise ValueError("it can't be blank")
        try:
            n = int(value)
        except ValueError:
            raise ValueError("%r isn't a whole number" % (value,))
        low, high = {"port": (1024, 65535), "pin": (0, 99)}.get(kind) or extra
        if not low <= n <= high:
            raise ValueError("it's from %d to %d" % (low, high))
        return n
    value = (value or "").strip() if isinstance(value, str) or value is None else value
    if kind == "name":
        if not value:
            raise ValueError("a name can't be blank")
        if len(value) > NAME_MAX or not all(c.isalpha() or c.isdigit() or c == "-" for c in value):
            raise ValueError("a name is letters, digits and dashes, %d at most" % NAME_MAX)
    elif kind == "password":
        if value and not PASSWORD_MIN <= len(value) <= PASSWORD_MAX:
            raise ValueError("a password is %d to %d letters" % (PASSWORD_MIN, PASSWORD_MAX))
    elif kind == "side":
        if value not in [v for v, _ in extra]:
            raise ValueError("%r isn't one of %s" % (value, ", ".join(v for v, _ in extra)))
    elif kind == "address":
        address(value, 1)
    return value


def save(app, changes):
    """Keep *changes* (key -> value as typed) for *app*. Each is checked
    first, and nothing is kept when one fails: raises ValueError naming the
    field and why. Returns the settings now kept."""
    by_key = {f["key"]: f for f in fields(app)}
    kept = _read(app)
    for key, value in changes.items():
        f = by_key.get(key)
        if f is None:
            raise ValueError("%s has no setting %r" % (title(app), key))
        try:
            value = check(f["kind"], value, f["extra"])
        except ValueError as exc:
            raise ValueError("%s: %s" % (f["label"], exc))
        if value == f["default"] or (value == "" and not f["default"]):
            kept.pop(key, None)
        else:
            kept[key] = value
    data.app_dir(app)
    with open(_path(app), "wb") as f:
        f.write(json.dumps(kept).encode("utf-8"))
    return saved(app)
