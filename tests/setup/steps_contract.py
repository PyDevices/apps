# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check shared Setup state and its Wi-Fi adapter without opening a radio."""

import os

import boarddev
import wifi_manager
from applibs import setup
from applibs.app import assistants, data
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
assert not wifi.available()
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
wifi_manager.forget = lambda ssid: False
forgot = setup.submit("wifi", {"action": "forget", "ssid": "test"})
assert not forgot.ok and forgot.message == "Could not forget test"
network[1] = None
assert not wifi.done()
setup.skip("wifi")
assert all(row["id"] != "wifi" or row["skipped"] for row in setup.snapshot())
setup.unregister("wifi")
name = steps.name()
assert not name.available()
name.available = lambda: True
setup.register(name)
assert not setup.submit("name", {"name": "-invalid"}).ok
assert setup.submit("name", {"name": "workshop"}).ok and name.done()
assert boarddev.name() == "workshop"
assert setup.submit("assistant", {"name": "Desk", "base_url": "http://desk.local/v1", "key": "example-key"}).ok

server = assistants.load()[0]
assert server["base_url"] == "http://desk.local/v1"
with open(server["key_file"]) as f:
    assert f.read() == "example-key\n"
assert "example-key" not in repr([field.value for field in steps.assistant().fields()])
assert setup.submit("assistant", {"name": "Desk", "base_url": "http://desk.local:5000/v1"}).ok
assert assistants.load()[0]["key_file"] == server["key_file"]
for field in ("name", "base_url", "key"):
    values = {"name": "Desk", "base_url": "http://desk.local/v1", "key": "example-key"}
    values[field] = 42
    assert not setup.submit("assistant", values).ok
assert assistants.load()[0]["key_file"] == server["key_file"]

external_key = os.getenv("APPKIT_TEST_DIR") + "/assistant-0123456789abcdef.key"
with open(external_key, "w") as f:
    f.write("external-key\n")
manual_key = data.join(data.root(), "manual.key")
with open(manual_key, "w") as f:
    f.write("manual-key\n")
assistants.write([
    assistants.load()[0],
    {"name": "External", "base_url": "http://desk.local/v1", "key_file": external_key},
    {"name": "Manual", "base_url": "http://desk.local/v1", "key_file": manual_key},
])
for label in ("Desk", "External", "Manual"):
    assert setup.submit("assistant", {"name": label, "base_url": "http://desk.local/v1", "key": "new-key"}).ok
with open(assistants.load()[0]["key_file"]) as f:
    assert f.read() == "new-key\n"
assert server["key_file"].split("/")[-1] not in os.listdir(data.root()), "the replaced key is still in the data root"
with open(external_key) as f:
    assert f.read() == "external-key\n"
with open(manual_key) as f:
    assert f.read() == "manual-key\n"
print("Setup contract: 0 failed")
