# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the Wi-Fi, board name and assistant steps from their existing stores."""

import os
import sys
from binascii import hexlify

from . import Field, Result, Step

try:
    import boarddev as _boarddev
except ImportError:
    _boarddev = None
try:
    import wifi_manager as _wifi
except ImportError:
    _wifi = None


def _on_board():
    return not (sys.implementation.name == "cpython" or sys.platform in
                ("linux", "darwin", "win32", "android", "webassembly", "emscripten", "wasi"))


def _has_wifi():
    if not (_on_board() and hasattr(_wifi, "join")):
        return False
    try:
        module, radio = ("wifi", "radio") if sys.implementation.name == "circuitpython" else ("network", "WLAN")
        return hasattr(__import__(module), radio)
    except ImportError:
        return False


def wifi():
    """Describe joining, scanning and forgetting Wi-Fi networks."""
    scan = None

    def fields():
        return [Field("ssid", "Network", choices=scan), Field("ip", "Address", "status", _wifi.ip()),
                Field("password", "Password", "password"), Field("hidden", "Hidden network", "checkbox"),
                Field("saved", "Saved networks", "saved", choices=_wifi.networks())]

    def apply(values):
        nonlocal scan
        action = values.get("action", "join")
        if action == "scan":
            scan = _wifi.scan()
            return Result(scan is not None, "The radio could not scan" if scan is None else "")
        ssid = values.get("ssid")
        if not isinstance(ssid, str) or not ssid:
            return Result(False, "Choose a network")
        if action == "forget":
            return Result(_wifi.forget(ssid), "Forget %s" % ssid)
        if action != "join":
            return Result(False, "Unknown Wi-Fi action")

        password, hidden = values.get("password", ""), values.get("hidden", False)
        if not isinstance(password, str) or not isinstance(hidden, bool):
            return Result(False, "Enter a password and choose whether the network is hidden")

        def join():
            try:
                return Result(message=_wifi.join(ssid, password, hidden))
            except OSError as exc:
                reason = str(exc)
                if "password that previously worked" in reason:
                    reason += ". If the password is right, restart the board."
                return Result(False, reason)

        return Result(message="Joining %s" % ssid, wait=True, then=join)

    return Step("wifi", "Wi-Fi", fields=fields, apply=apply,
                done=lambda: bool(_wifi.ip() or _wifi.networks()), available=_has_wifi)


def name():
    """Describe editing the board name."""
    def apply(values):
        _boarddev.name(values["name"])
        return Result(message=_boarddev.name())

    def done():
        current = _boarddev.name()
        prefix = _boarddev.NAME_PREFIX
        suffix = current[len(prefix):]
        return not (current.startswith(prefix) and len(suffix) == 6 and
                    all(c in "0123456789abcdef" for c in suffix))

    return Step("name", "Board name", fields=lambda: [Field("name", "Name", value=_boarddev.name())],
                apply=apply, done=done,
                available=lambda: _on_board() and _boarddev is not None)


def assistant():
    """Describe adding or editing an assistant server by name."""
    def fields():
        from applibs.app import assistants as store


        servers = store.load()
        return [Field("name", "Name", choices=[s["name"] for s in servers]),
                Field("base_url", "Address", choices={s["name"]: s["base_url"] for s in servers}),
                Field("key", "API key", "password")]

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
                return Result(False, "Enter the API key on one line")
            path = data.join(data.root(), "assistant-%s.key" % hexlify(os.urandom(8)).decode())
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
                    os.remove(path)
                except OSError:
                    pass
            raise
        return Result()

    def done():
        from applibs.app import assistants as store

        return bool(store.load())

    return Step("assistant", "Assistant", fields=fields, apply=apply, done=done)
