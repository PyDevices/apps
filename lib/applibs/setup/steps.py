# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the Wi-Fi, board name and assistant steps from their existing stores."""

import os as _os
import sys as _sys
from binascii import hexlify as _hexlify

from . import Field as _Field, Result as _Result, Step as _Step

try:
    import boarddev as _boarddev
except ImportError:
    _boarddev = None
try:
    import wifi_manager as _wifi
except ImportError:
    _wifi = None


def _on_board():
    return not (_sys.implementation.name == "cpython" or _sys.platform in
                ("linux", "darwin", "win32", "android", "webassembly", "emscripten", "wasi"))


def _has_wifi():
    if not (_on_board() and hasattr(_wifi, "join")):
        return False
    try:
        module, radio = ("wifi", "radio") if _sys.implementation.name == "circuitpython" else ("network", "WLAN")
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
            return _Result(_wifi.forget(ssid), "Forget %s" % ssid)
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
                available=lambda: _on_board() and _boarddev is not None)


def assistant():
    """Describe adding or editing an assistant server by name."""
    def fields():
        from applibs.app import assistants as store


        servers = store.load()
        return [_Field("name", "Name", choices=[s["name"] for s in servers]),
                _Field("base_url", "Address", choices={s["name"]: s["base_url"] for s in servers}),
                _Field("key", "API key", "password")]

    def apply(values):
        from applibs.app import assistants as store, data

        servers = store.load()
        label, address = values["name"].strip(), values["base_url"].strip()
        server = next((s for s in servers if s["name"] == label), None)
        if server is None:
            server = {"name": label}
            servers.append(server)
        server["base_url"] = address
        key = values.get("key")
        if key:
            if "\n" in key or "\r" in key:
                return _Result(False, "Enter the API key on one line")
            path = data.join(data.root(), "assistant-%s.key" % _hexlify(_os.urandom(8)).decode())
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
        return _Result()

    def done():
        from applibs.app import assistants as store

        return bool(store.load())

    return _Step("assistant", "Assistant", fields=fields, apply=apply, done=done)
