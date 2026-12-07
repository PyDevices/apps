# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Save a track to your Spotify library.

Saves one track, then asks Spotify whether it is saved and prints the answer, which should be ``True``. On first run it opens a browser to log in to Spotify and saves the tokens in ``tokens.json``, which later runs reuse.

Needs: CPython, a ``sayso.local.json`` in the project root with your Spotify app's client ID, client secret and redirect URI, and write examples turned on: copy ``examples/write_examples.json.example`` to ``examples/write_examples.json`` and set ``allow_write_examples`` to true. This example changes your Spotify account.

Run it:

    cd lib/sayso
    python examples/write_refresh_token_save_track.py

Tested on: MicroPython 1.30.0-preview on a Waveshare ESP32-P4-WIFI6 board, run from its Wi-Fi with the files in /data/spotify and ``os.path`` supplied by a small stand-in, since MicroPython has none.
"""

from _bootstrap import bootstrap

# Make the sayso library importable from this checkout.
bootstrap()

from sayso import SpotifyClient
from config import require_write_examples


# Change these to match your setup.
TRACK_ID = "11dFghVXANMlKmJXsNCbNl"


def main():
    # Stop unless write examples are turned on in write_examples.json.
    require_write_examples()
    client = SpotifyClient()
    uri = "spotify:track:" + TRACK_ID
    client.save_library_items([uri])

    # Ask Spotify whether it is saved now.
    saved = client.library_contains([uri])
    print("saved:", saved[0])


if __name__ == "__main__":
    main()
