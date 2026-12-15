# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check the audio constructors with and without the optional extensions."""

import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import audiomixer
import synthio

ROOT = Path(__file__).resolve().parents[1]


class AudioChoices(unittest.TestCase):
    def test_stompbox_sinks(self):
        class Opened(Exception):
            pass

        for extended in (True, False):
            for path in ("app", "c_path", "drift_path"):
                with self.subTest(extended=extended, path=path):
                    driver = Mock(side_effect=Opened)
                    legacy = Mock(side_effect=Opened) if extended else driver
                    modules = {
                        "_audioif": Mock(), "audiodev": Mock(),
                        "audiobusio": SimpleNamespace(I2SOut=legacy),
                        "audioutility": SimpleNamespace(I2SOut=driver) if extended else SimpleNamespace(),
                    }
                    with patch.dict(sys.modules, modules), patch("builtins.print"), \
                            patch.object(sys, "path", [str(ROOT)] + sys.path), \
                            patch.object(sys, "argv", [path, "out=test"]):
                        with self.assertRaises(Opened):
                            if path == "app":
                                from apps.stompbox.outputs import WasapiOutput
                                WasapiOutput("test")
                            else:
                                runpy.run_path(str(ROOT / "tools/stompbox" / (path + ".py")))
                    driver.assert_called_once_with(0, 1, 2, sample_rate=48000,
                                                   sink="wasapi:48000:2:10:20@test")

    def test_chime_mixer(self):
        for extended in (True, False):
            with self.subTest(extended=extended):
                mixer = Mock(wraps=audiomixer.Mixer)
                utility = SimpleNamespace(Mixer=mixer) if extended else None
                with patch.dict(sys.modules, {"audioutility": utility, "multimer": Mock()}):
                    chimes = runpy.run_path(str(ROOT / "lib/applibs/time/chimes.py"))["Chimes"]()
                    output = chimes.mix(48000)
                    self.assertIsInstance(output, audiomixer.Mixer)
                    self.assertEqual(mixer.call_count, int(extended))

    def test_bit_world_synth(self):
        for extended in (True, False):
            with self.subTest(extended=extended):
                synth = Mock(wraps=synthio.Synthesizer)
                voices = SimpleNamespace(Synthesizer=synth) if extended else SimpleNamespace()
                board = Mock()
                board.audio_out.return_value.format = SimpleNamespace(rate=48000, channels=2)
                with patch.dict(sys.modules, {"audiovoices": voices, "bit_palette": Mock()}):
                    engine = runpy.run_path(str(ROOT / "apps/bitworld/bit_sound.py"))["SoundEngine"]
                    self.assertTrue(engine(board).ready)
                    self.assertEqual(synth.call_count, int(extended))
