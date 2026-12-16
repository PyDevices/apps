# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Search Spotify for tracks with your app's own credentials.

Signs in with the Client Credentials flow, which needs your app's client ID
and secret but no user login, and searches the catalogue for tracks. It
prints the first few matches as title and artists. Success is a list of
tracks printing under the search text.

Needs: CPython with requests, MicroPython or CircuitPython. To search,
connect to the network and put your Spotify app's client ID and secret in
sayso.local.json in the working folder. Without it you get setup instructions.

Run it:

    cd lib/sayso
    python examples/sayso_simpletest.py

Tested on: unix MicroPython 1.30.0-preview.395.gced2dfa37c,
unix CircuitPython 11.0.0 and CPython 3.12.3 on Linux (without credentials).
"""

from _bootstrap import bootstrap

# Make the sayso library importable from this checkout.
bootstrap()

from sayso import SpotifyClient, SpotifyConfigError, credentials_from_config, load_config

# Change these to match your setup.
SEARCH_TEXT = "Blue in Green"
COUNT = 3  # how many tracks to print, 1 to 10

# Read your app's credentials from sayso.local.json.
try:
    client_id, client_secret = credentials_from_config(load_config())
except SpotifyConfigError as error:
    print("Needs Spotify configuration.", error)
    raise SystemExit

# Search for tracks. The client fetches its access token on the first call.
client = SpotifyClient(client_id=client_id, client_secret=client_secret)
results = client.search(SEARCH_TEXT, ["track"], limit=COUNT)

# Print each track with its artists.
print("tracks matching", SEARCH_TEXT + ":")
for track in results.tracks.items:
    print("-", track.name, "by", ", ".join(artist.name for artist in track.artists))
