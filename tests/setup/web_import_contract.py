# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Setup loads the assistant store before it answers a request.

On a MicroPython board a request is served from the socket's callback, which
can run while another task is part-way through importing the store. The page
then reads a module that has no ``load`` yet. Serving first loads the store,
so there is nothing left to import mid-request.
"""

import sys

import httpserver
from applibs.setup import web

STORE = "applibs.app.assistants"
assert STORE not in sys.modules, "the test starts with the store not imported"

server = httpserver.start(8081, "127.0.0.1")
web._host = lambda: "board"
web.serve()
store = sys.modules.get(STORE)
assert store is not None and hasattr(store, "load"), "serve() leaves the assistant store fully imported"
assert web.url() is not None
web.stop()
server.close()
print("web_import_contract: 0 failed")
