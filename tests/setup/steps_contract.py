# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check shared Setup state and its Wi-Fi adapter without opening a radio."""

import boarddev
import wifi_manager
from applibs import setup
from applibs.setup import steps

assert all(hasattr(wifi_manager, method) for method in ("scan", "join", "ip"))
saved = {}
network = ["", None]


def join(ssid, password, hidden=False):
    if password == "wrong":
        raise OSError("password refused")
    saved[ssid] = password, hidden
    network[:] = [ssid, "192.0.2.10"]
    return network[1]


wifi_manager.scan = lambda: None
wifi_manager.join = join
wifi_manager.ip = lambda: network[1]
wifi_manager.networks = lambda: list(saved)
wifi_manager.forget = lambda ssid: saved.pop(ssid) is not None
wifi = steps.wifi()
wifi.available = lambda: True
setup.register(wifi)
assert setup.pending()
assert not setup.submit("wifi", {"action": "scan"}).ok
wifi_manager.scan = lambda: {"test": -42}
assert setup.submit("wifi", {"action": "scan"}).ok
assert setup.snapshot()[0]["fields"][0].choices == {"test": -42}
result = setup.submit("wifi", {"ssid": "test", "password": "one", "hidden": True})
assert result.wait and not saved
assert not setup.submit("wifi", {"ssid": "other"}).ok
assert result.then().ok and wifi.done()
assert saved == {"test": ("one", True)}
assert not result.then().ok
assert not setup.submit("wifi", {"ssid": "test", "password": "wrong"}).then().ok
assert saved == {"test": ("one", True)}
assert setup.submit("wifi", {"action": "forget", "ssid": "test"}).ok and not saved
network[1] = None
assert not wifi.done()
setup.skip("wifi")
assert all(row["id"] != "wifi" or row["skipped"] for row in setup.snapshot())
setup.unregister("wifi")
name = steps.name()
name.available = lambda: True
setup.register(name)
assert not setup.submit("name", {"name": "-invalid"}).ok
assert setup.submit("name", {"name": "workshop"}).ok and name.done()
assert boarddev.name() == "workshop"
assert setup.submit("assistant", {"name": "Desk", "base_url": "http://desk.local/v1", "key": "example-key"}).ok

from applibs.app import assistants

server = assistants.load()[0]
assert server["base_url"] == "http://desk.local/v1"
with open(server["key_file"]) as f:
    assert f.read() == "example-key\n"
assert "example-key" not in repr([field.value for field in steps.assistant().fields()])
assert setup.submit("assistant", {"name": "Desk", "base_url": "http://desk.local:5000/v1"}).ok
assert assistants.load()[0]["key_file"] == server["key_file"]
print("Setup contract: 0 failed")
