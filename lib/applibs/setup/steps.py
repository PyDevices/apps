# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the Wi-Fi, board name and assistant steps from their existing stores."""

import os as _os
from binascii import hexlify as _hexlify
from errno import ENOENT as _ENOENT

from applibs.app import host as _host
from applibs.app._board import _has_role

from . import Field as _Field, Result as _Result, Step as _Step

try:
    import boarddev as _boarddev
except ImportError:
    _boarddev = None
try:
    import wifi_manager as _wifi
except ImportError:
    _wifi = None


def _has_wifi():
    host = _host()
    if host not in ("board", "circuitpython") or not hasattr(_wifi, "join"):
        return False
    if not _has_role("wlan"):  # a board config without Wi-Fi, such as Ethernet only
        return False
    try:
        module, radio = ("wifi", "radio") if host == "circuitpython" else ("network", "WLAN")
        return hasattr(__import__(module), radio)
    except ImportError:
        return False


def wifi():
    """Describe joining, scanning and forgetting Wi-Fi networks."""
    scan = None

    def fields():
        return [_Field("ssid", "Network", choices=scan), _Field("ip", "Address", "status", _wifi.ip()),
                _Field("password", "Password", "password"), _Field("hidden", "Hidden network", "checkbox"),
                _Field("saved", "Saved networks", "saved", choices=_wifi.networks())]

    def apply(values):
        nonlocal scan
        action = values.get("action", "join")
        if action == "scan":
            scan = _wifi.scan()
            return _Result(scan is not None, "The radio could not scan" if scan is None else "")
        ssid = values.get("ssid")
        if not isinstance(ssid, str) or not ssid:
            return _Result(False, "Choose a network")
        if action == "forget":
            if not _wifi.forget(ssid):
                return _Result(False, "Could not forget %s" % ssid)
            return _Result(message="Forgot %s" % ssid)
        if action != "join":
            return _Result(False, "Unknown Wi-Fi action")

        password, hidden = values.get("password", ""), values.get("hidden", False)
        if not isinstance(password, str) or not isinstance(hidden, bool):
            return _Result(False, "Enter a password and choose whether the network is hidden")

        def join():
            try:
                return _Result(message=_wifi.join(ssid, password, hidden))
            except OSError as exc:
                reason = str(exc)
                if "password that previously worked" in reason:
                    reason += ". If the password is right, restart the board."
                return _Result(False, reason)

        return _Result(message="Joining %s" % ssid, wait=True, then=join)

    return _Step("wifi", "Wi-Fi", fields=fields, apply=apply,
                done=lambda: bool(_wifi.ip() or _wifi.networks()), available=_has_wifi)


def name():
    """Describe editing the board name."""
    def apply(values):
        _boarddev.name(values["name"])
        return _Result(message=_boarddev.name())

    def done():
        current = _boarddev.name()
        prefix = _boarddev.NAME_PREFIX
        suffix = current[len(prefix):]
        return not (current.startswith(prefix) and len(suffix) == 6 and
                    all(c in "0123456789abcdef" for c in suffix))

    return _Step("name", "Board name", fields=lambda: [_Field("name", "Name", value=_boarddev.name())],
                apply=apply, done=done,
                available=lambda: _host() in ("board", "circuitpython") and _boarddev is not None)


def assistant():
    """Describe adding or editing an assistant server by name."""
    def fields():
        from applibs.app import assistants as store

        servers = store.load()
        return [_Field("name", "Name", choices=[s["name"] for s in servers]),
                _Field("base_url", "Address", choices=[s["base_url"] for s in servers]),
                _Field("key", "API key", "password")]

    def apply(values):
        from applibs.app import assistants as store, data

        label, address = values.get("name"), values.get("base_url")
        key = values.get("key", "")
        if not isinstance(label, str) or not isinstance(address, str):
            return _Result(False, "Enter a name and address as text")
        if not isinstance(key, str) or "\n" in key or "\r" in key:
            return _Result(False, "Enter the API key on one line")

        label, address = label.strip(), address.strip()
        servers = store.load()
        matches = [s for s in servers if s["name"] == label]
        server = matches[0] if matches else None
        if server is None:
            server = {"name": label}
            servers.append(server)
        server["base_url"] = address
        if key:
            previous = server.get("key_file", "")
            prefix = data.join(data.root(), "assistant-")
            path = "%s%s.key" % (prefix, _hexlify(_os.urandom(8)).decode())
            server["key_file"] = path
        store.check({"servers": servers}, store.path())
        try:
            if key:
                with open(path, "w") as f:
                    f.write(key + "\n")
            store.write(servers)
        except OSError:
            if key:
                try:
                    _os.remove(path)
                except OSError:
                    pass
            raise
        if key and previous != path and previous.startswith(prefix) and previous.endswith(".key"):
            token = previous[len(prefix):-4]
            # Keep manually configured keys and keys another server still uses.
            if (len(token) == 16 and all(c in "0123456789abcdef" for c in token)
                    and not any(s.get("key_file") == previous for s in servers)):
                try:
                    _os.remove(previous)
                except OSError as exc:
                    if exc.args[0] != _ENOENT:
                        return _Result(False, "The new key was saved, but the old key could not be removed")
        return _Result()

    def done():
        from applibs.app import assistants as store

        return bool(store.load())

    return _Step("assistant", "Assistant", fields=fields, apply=apply, done=done)
