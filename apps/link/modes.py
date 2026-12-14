# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Choose the roles and sound triggers for each Link mode."""

RATE = 16000
HOLD_MS = 1500
TALK_MS = 60000


def room_voice(medialink):
    """Use all sounds for the monitor, including on older medialink."""
    try:
        return medialink.VoiceActivity(RATE, hold_ms=HOLD_MS, speech_only=False)
    except TypeError:
        return medialink.VoiceActivity(RATE, hold_ms=HOLD_MS)


def hands_free_voice(medialink, manifest):
    voice = medialink.VoiceActivity(RATE, hold_ms=800)
    if not manifest:
        return voice
    from applibs.app import places

    mounted = places.mount()
    try:
        path = places.find("models", manifest)
        if path is None:
            raise OSError("%s is in none of %s" % (manifest, places.where_text("models")))
        return medialink.WakeWord(path, RATE, voice=voice)
    finally:
        places.unmount(mounted)


def roles(mode, setup):
    """Return the name to advertise, name to look for, and controls to use."""
    side = setup.get("side")
    if mode == "baby_monitor":
        name = setup["name"]
        return (name, None, "room") if side == "monitor" else (None, name, "listen")
    if mode == "doorbell":
        name = setup["house"]
        return (None, name, "ring") if side == "door" else (name, None, "answer")
    if mode == "video_doorbell":
        name = setup["door"]
        return (name, None, "door_video") if side == "door" else (None, name, "inside")
    if mode == "surveillance_camera":
        name = setup["camera"]
        return (name, None, "stream") if side == "camera" else (None, name, "watch")
    return setup["name"], setup["peer"], "voice" if mode == "hands_free" else "talk"
