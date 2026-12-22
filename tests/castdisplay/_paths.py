# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Put castdisplay and the OmniPython it builds on at the front of the path.

castdisplay comes from this repository's ``lib``. displaydev, audiodev,
boarddev, ``inputevents``, ``keycodes`` and ``boardssdp`` come from
``OMNIPYTHON_LIB`` (an omnipython checkout's ``lib``), or from a checkout
beside this repository; endpointkit and ``hostnet`` from the same checkout's
``packages/endpointkit`` and ``utils``.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OMNIPYTHON_LIB = os.environ.get("OMNIPYTHON_LIB") or os.path.join(os.path.dirname(ROOT), "omnipython", "lib")
OMNIPYTHON = os.path.dirname(OMNIPYTHON_LIB)

for _path in (os.path.join(OMNIPYTHON, "utils"), os.path.join(OMNIPYTHON, "packages", "endpointkit"), OMNIPYTHON_LIB, os.path.join(ROOT, "lib")):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)
