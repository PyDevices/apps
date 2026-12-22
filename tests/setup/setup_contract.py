# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that Setup shares store state across clients and serializes writes."""

import os
import sys

from applibs import setup

store = {}


def apply(values):
    def finish():
        store["name"] = values["name"]
        return setup.Result()
    return setup.Result(wait=True, then=finish)


step = setup.Step("name", "Name", fields=lambda: [setup.Field("name", "Name", value=store.get("name"))],
                  apply=apply, done=lambda: "name" in store)
setup.register(step)
assert setup.pending()
waiting = setup.submit("name", {"name": "desk"})
assert waiting.wait and not store and setup.snapshot()[0]["busy"]
assert not setup.submit("name", {"name": "other"}).ok
assert waiting.then().ok and not waiting.then().ok
assert setup.snapshot()[0]["fields"][0].value == "desk" and not setup.pending()
store.clear()
assert setup.pending()
setup.skip("name")
assert not setup.pending() and setup.snapshot()[0]["skipped"]
setup.unregister("name")
assert not setup.snapshot()

root = os.getenv("APPKIT_TEST_DIR")
sys.path.append(root)
for package in ("plain", "sign_in"):
    os.mkdir(root + "/" + package)
    with open(root + "/" + package + "/__init__.py", "w") as f:
        f.write("raise RuntimeError('an app without a step was imported')" if package == "plain" else "")
with open(root + "/sign_in/setupstep.py", "w") as f:
    f.write("from applibs.setup import Step\n"
            "def step():\n"
            "    return Step('login', 'Login', fields=list, apply=dict, done=lambda: False)\n")


class Catalog:
    names = ("plain", "sign_in", "script")

    def module(self, name):
        return name

    def is_script(self, name):
        return name == "script"


setup.discover(Catalog())
setup.discover(Catalog())
assert [row["id"] for row in setup.snapshot()] == ["login"]
print("Setup contract: 0 failed")
