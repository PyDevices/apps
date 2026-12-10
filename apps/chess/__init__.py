# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""chess: play chess against the engine or another player on the network.
applibs.app calls ``main(scope)``.

Importing this does nothing and imports nothing else: the app's modules
load when it opens.
"""

__all__ = ["main"]


def main(scope):
    """Run Chess on *scope*; returns the running app."""
    from .app import App

    return App(scope)
