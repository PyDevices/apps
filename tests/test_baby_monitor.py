# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Baby monitor sends every sound in the room, not just voices.

Hands-free calls start a turn only on a voice, but a thud from the cot
matters to a baby monitor as much as a cry. These check the monitor asks
medialink for every sound, against a stand-in medialink and, where an
omnipython checkout is beside this one (or at ``$HMILINK_PATH``), the real
one.

    python -m unittest tests.test_baby_monitor
"""

import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

TESTS = pathlib.Path(__file__).resolve().parent
APP = TESTS.parent / "apps" / "medialink_baby_monitor" / "__init__.py"


def _load():
    # The app's screen needs applibs.app and applibs.ui; choosing the voice doesn't.
    stubs = {
        "applibs.app": types.SimpleNamespace(connections=None, linkapps=None, services=None),
        "applibs.ui": types.SimpleNamespace(look=None),
    }
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("baby_monitor_app", APP)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


app = _load()


class Recorded:
    """A VoiceActivity stand-in that keeps what it was built with."""

    def __init__(self, rate=16000, channels=1, *, hold_ms=600, detector=None, speech_only=True):
        self.rate = rate
        self.hold_ms = hold_ms
        self.speech_only = speech_only


class Older:
    """A VoiceActivity from before speech_only, which sent every sound."""

    def __init__(self, rate=16000, channels=1, *, hold_ms=600, detector=None):
        self.rate = rate
        self.hold_ms = hold_ms


def _lib():
    explicit = os.environ.get("HMILINK_PATH")
    if explicit:
        return explicit
    for parent in TESTS.parents:
        candidate = parent / "omnipython" / "lib"
        if (candidate / "medialink").is_dir():
            return str(candidate)
    return None


class VoiceTest(unittest.TestCase):
    def test_the_monitor_sends_every_sound_not_only_voices(self):
        voice = app.room_voice(types.SimpleNamespace(VoiceActivity=Recorded))
        self.assertIs(voice.speech_only, False)

    def test_it_keeps_its_rate_and_hold(self):
        voice = app.room_voice(types.SimpleNamespace(VoiceActivity=Recorded))
        self.assertEqual((voice.rate, voice.hold_ms), (app.RATE, app.HOLD_MS))

    def test_an_older_medialink_still_gives_a_voice(self):
        voice = app.room_voice(types.SimpleNamespace(VoiceActivity=Older))
        self.assertEqual((voice.rate, voice.hold_ms), (app.RATE, app.HOLD_MS))

    def test_the_real_medialink_is_asked_for_every_sound(self):
        lib = _lib()
        if lib is None:
            self.skipTest("no omnipython checkout for medialink")
        sys.path.insert(0, lib)
        try:
            import medialink
        except ImportError as e:
            self.skipTest("medialink doesn't import here: %s" % (e,))
        finally:
            sys.path.remove(lib)
        voice = app.room_voice(medialink)
        if not hasattr(voice, "speech_only"):
            self.skipTest("this medialink predates speech_only")
        self.assertIs(voice.speech_only, False)
        self.assertEqual(voice.onset_ms, 0)


if __name__ == "__main__":
    unittest.main()
