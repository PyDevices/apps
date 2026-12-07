# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make the sayso library importable from this checkout.

The examples import this first. It adds the project's ``lib`` folder to ``sys.path``, so they run from a clone without installing the package. If you installed sayso, you can delete the two lines that use it.

Needs: CPython or MicroPython.

Run it: the examples import it first.

    from _bootstrap import bootstrap
    bootstrap()

Tested on: CPython 3.12 on Linux and MicroPython 1.30.0-preview on a Waveshare ESP32-P4-WIFI6 board, imported by the sayso examples.
"""

import sys

try:
    from os.path import abspath, dirname
except ImportError:
    # MicroPython has no os.path: paths there are plain strings split on "/".
    def abspath(path):
        return path

    def dirname(path):
        head = path.rpartition("/")[0]
        if head:
            return head
        return "/" if path.startswith("/") else "."


def bootstrap():
    # Put <repository root>/lib first on the import path, once.
    lib = dirname(dirname(dirname(abspath(__file__))))
    if lib not in sys.path:
        sys.path.insert(0, lib)
