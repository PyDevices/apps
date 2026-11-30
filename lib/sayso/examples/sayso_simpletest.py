# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Search Spotify for tracks with your app's own credentials.

Signs in with the Client Credentials flow, which needs your app's client ID
and secret but no user login, and searches the catalogue for tracks. It
prints the first few matches as title and artists. Success is a list of
tracks printing under the search text.

Needs: CPython with requests, a network connection, and a
``sayso.local.json`` in the project root with your Spotify app's client ID,
client secret and redirect URI.

Run it:

    cd lib/sayso
    python examples/sayso_simpletest.py

Tested on: MicroPython 1.30.0-preview on a Waveshare ESP32-P4-WIFI6 board, run from its Wi-Fi with the files in /data/spotify and ``os.path`` supplied by a small stand-in, since MicroPython has none.
"""

from _bootstrap import bootstrap

# Make the sayso library importable from this checkout.
bootstrap()

from sayso import SpotifyClient, credentials_from_config, load_config

# Change these to match your setup.
SEARCH_TEXT = "Blue in Green"
COUNT = 3  # how many tracks to print, 1 to 10

# Read your app's credentials from sayso.local.json.
client_id, client_secret = credentials_from_config(load_config())

# Search for tracks. The client fetches its access token on the first call.
client = SpotifyClient(client_id=client_id, client_secret=client_secret)
results = client.search(SEARCH_TEXT, ["track"], limit=COUNT)

# Print each track with its artists.
print("tracks matching", SEARCH_TEXT + ":")
for track in results.tracks.items:
    print("-", track.name, "by", ", ".join(artist.name for artist in track.artists))
