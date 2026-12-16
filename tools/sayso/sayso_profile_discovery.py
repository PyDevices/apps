# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Print the signed-in Spotify user's profile."""

import sys

# Find lib beside tools even when you start in another folder.
folder = __file__.replace("\\", "/").rpartition("/")[0] or "."
sys.path.insert(0, folder + "/../../lib")

from sayso import SpotifyClient, SpotifyConfigError

try:
    client = SpotifyClient()
except SpotifyConfigError as error:
    print("Needs Spotify configuration.", error)
else:
    print(client.me())
