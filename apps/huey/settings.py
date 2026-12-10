# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The app's own settings: how Huey sounds and acts, apart from which server he talks to.

The server is the device's: the assistant chosen in the picker, from the
servers in ``assistants.json`` (`applibs.app.assistants`). Huey keeps only his
own preferences here, and may name another chat model, voice or rate of
speech than the server's.

They are one JSON file, ``settings.json`` in the app's data folder
(``/data/huey`` on a board). `load` reads it over `DEFAULTS`, so the file
holds only what differs, and no file at all means the defaults.
"""

import json

import chatclient

#: Every setting and its value when the file doesn't give one.
DEFAULTS = {
    # the chat model to ask, or "" for the chosen server's chat_model
    "model": "",
    # a voice the speech model has, or "" for the server's voice (or the speech model's own)
    "voice": "",
    # the rate of speech that comes back as bare PCM, or 0 for the server's
    # speech_rate (24000 when it gives none); WAV carries its own
    "speech_rate": 0,
    # how loud Huey speaks, 0 to 100
    "volume": 80,
    # the longest question, in seconds
    "listen_seconds": 12,
    # where Huey is when the app opens: coast, bench or desk
    "place": "desk",
}

#: Settings this file held before the servers moved to ``assistants.json``:
#: still allowed, so an old file loads, and never read.
MOVED = ("base_url", "key_file", "stt_model", "chat_model", "tts_model", "servers")

#: What a server's bare PCM is when neither Huey nor the server says.
SPEECH_RATE = 24000


def load(path):
    """The settings: `DEFAULTS`, with what the file at *path* gives over them.

    Raises:
        ValueError: The file isn't a JSON object, or names a setting there
            isn't, or gives one the wrong kind of value.
    """
    settings = dict(DEFAULTS)
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        return settings
    try:
        given = json.loads(text)
    except ValueError:
        raise ValueError("%s isn't JSON" % path)
    if not isinstance(given, dict):
        raise ValueError("%s isn't a JSON object" % path)
    for name in given:
        if name in MOVED:
            continue
        if name not in DEFAULTS:
            raise ValueError("%s has no setting %r" % (path, name))
        if type(given[name]) is not type(DEFAULTS[name]):
            raise ValueError("%s: %r should be %s" % (path, name, "a number" if isinstance(DEFAULTS[name], int) else "text"))
        settings[name] = given[name]
    return settings


def server(settings, chosen):
    """What Huey talks to: the *chosen* server (`applibs.app.assistants.chosen`) with his own *settings* over it.

    Returns:
        A dict with ``base_url``, ``key_file``, the three models, ``voice``
        and ``speech_rate``, and his own settings beside them.
    """
    out = dict(settings)
    for name in ("base_url", "key_file", "stt_model", "chat_model", "tts_model"):
        out[name] = chosen.get(name, "")
    out["chat_model"] = settings["model"] or out["chat_model"]
    out["voice"] = settings["voice"] or chosen.get("voice", "")
    out["speech_rate"] = settings["speech_rate"] or chosen.get("speech_rate") or SPEECH_RATE
    return out


def read_key(settings):
    """The API key the server's ``key_file`` names, or ``""`` when it names no file.

    Raises:
        OSError: The key file isn't there, or is empty.
    """
    return chatclient.read_key(settings["key_file"])
