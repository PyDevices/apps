# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Check that a large mono clip fits and keeps its samples."""

import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from test_engine import _find, audio_libs

ROOT = Path(__file__).resolve().parent.parent

#: A mono clip, through no pedal, a mono pedal and a stereo one, reaches both
#: channels of the desktop output.
DESKTOP_CHECK = """
import sys
from array import array
from audiodev import pump
from apps.stompbox import BLOCK_FRAMES, CHANNELS, effects, engine, inputs

class Out:
    sample = None
    def play(self, sample):
        self.sample = sample
    def service(self):
        pass
    def close(self):
        pass

block = bytearray(BLOCK_FRAMES * CHANNELS * 2)
renderer = pump.OfflineRenderer(len(block))
for pedal in (None, "Distortion", "Reverb"):
    out = Out()
    eng = engine.Engine(out)
    clip = inputs.ClipInput(sys.argv[1])
    assert clip.channel_count == 2, clip.channel_count
    if pedal:
        eng.add(effects.Pedal(pedal))
    eng.set_input(clip)
    eng._rewire(0)  # as loading a board does
    eng.play()
    left, right = [], []
    for _ in range(8):
        renderer.pull_into(out.sample, block)
        eng.service()
        samples = array("h", bytes(block))
        left.extend(samples[0::2])
        right.extend(samples[1::2])
    assert any(left) and any(right), pedal
    if pedal != "Reverb":
        assert left == right, pedal
    eng.close()
print("desktop passed")
"""


def _omnipython_lib():
    """omnipython's lib: ``$OMNIPYTHON_DIR``, else a checkout beside this one."""
    explicit = os.environ.get("OMNIPYTHON_DIR")
    if explicit:
        return os.path.join(explicit, "lib")
    for parent in ROOT.parents:
        candidate = parent / "omnipython" / "lib"
        if (candidate / "audiodev").is_dir():
            return str(candidate)
    raise unittest.SkipTest("no omnipython checkout: set OMNIPYTHON_DIR")


class ClipMemoryTest(unittest.TestCase):
    def test_formats_and_truncated_data(self):
        import struct
        from apps.stompbox import wavfile

        cases = ((1, 8, b"\x00\xff", [-32768, 32512]),
                 (1, 16, b"\x00\x80\xff\x7f", [-32768, 32767]),
                 (1, 24, b"\x00\x00\x80\x00\xff\x7f", [-32768, 32767]),
                 (1, 32, b"\x00\x00\x00\x80\x00\x00\xff\x7f", [-32768, 32767]),
                 (3, 32, struct.pack("<ff", -1.0, 1.0), [-32767, 32767]))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "clip.wav")
            for tag, bits, data, expected in cases:
                for channels in (1, 2):
                    with self.subTest(bits=bits, tag=tag, channels=channels):
                        header = (b"RIFF" + struct.pack("<I", 36 + len(data)) +
                                  b"WAVEfmt " + struct.pack("<IHHIIHH", 16, tag, channels,
                                  48000, 48000 * channels * bits // 8,
                                  channels * bits // 8, bits) + b"data" +
                                  struct.pack("<I", len(data)))
                        with open(path, "wb") as f:
                            f.write(header + data)
                        rate, ch, original = wavfile.read(path)
                        self.assertEqual((rate, ch, list(original)), (48000, channels, expected))
            with open(path, "wb") as f:
                f.write(header + data[:-1])
            with self.assertRaisesRegex(ValueError, "truncated"):
                wavfile.read(path)

    def test_desktop_mono_reaches_both_output_channels(self):
        # Run as test_stompbox runs its desktop check: in a child with the
        # audio checkouts and omnipython's lib on its path.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "clip.wav")
            with wave.open(path, "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x10\x27" * 4096)
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join(
                [str(ROOT)] + audio_libs() + [_omnipython_lib(), env.get("PYTHONPATH", "")])
            result = subprocess.run([sys.executable, "-c", DESKTOP_CHECK, path], env=env, cwd=tmp,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("desktop passed", result.stdout)

    def test_circuitpython_mono_reaches_both_channels(self):
        exe = _find("OMNIPYTHON_CIRCUITPYTHON", "circuitpython")
        if not exe:
            self.skipTest("no CircuitPython interpreter")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "clip.wav")
            with wave.open(path, "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x10\x27" * 4096)
            code = ("from apps.stompbox import inputs, engine; import audiocore,array; "
                    "clip=inputs.ClipInput(%r); assert clip.channel_count == 1; "
                    "graph=engine.Engine(None); graph.set_input(clip); "
                    "graph._in.voice[0].play(clip.source(), loop=True); "
                    "samples=[]; "
                    "[samples.extend(array.array('h', bytes(audiocore.get_buffer(graph._out)[1]))) "
                    "for _ in range(8)]; "
                    "assert any(samples); assert samples[::2] == samples[1::2]; "
                    "print('mono passed')") % path
            env = dict(os.environ)
            omni = _omnipython_lib()
            env["MICROPYPATH"] = ":".join([str(ROOT)] + audio_libs() + [omni, ".frozen"])
            result = subprocess.run([exe, "-X", "heapsize=16M", "-c", code], env=env,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("mono passed", result.stdout)

    def test_mono_clip_on_small_micropython_heap(self):
        exe = _find("OMNIPYTHON_MICROPYTHON", "micropython")
        if not exe:
            self.skipTest("no MicroPython interpreter")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "clip.wav")
            pattern = b"\x00\x80\xff\x7f\x34\x12\xcc\xed"
            with wave.open(path, "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                for _ in range(303100):
                    wav.writeframesraw(pattern)
            code = ("from apps.stompbox import inputs, engine; "
                    "clip = inputs.ClipInput(%r); "
                    "assert (clip.channel_count, clip.frames) == (1, 1212400); "
                    "assert list(clip._pcm[:4]) == [-32768, 32767, 4660, -4660]; "
                    "assert list(clip._pcm[-4:]) == list(clip._pcm[:4]); "
                    "graph = engine.Engine(None); graph.set_input(clip); "
                    "assert graph._in.channel_count == 1; "
                    "assert clip.source().channel_count == 1; print('clip passed')") % path
            env = dict(os.environ)
            omni = _omnipython_lib()
            env["MICROPYPATH"] = ":".join([str(ROOT)] + audio_libs() + [omni, ".frozen"])
            result = subprocess.run([exe, "-X", "heapsize=5M", "-c", code], env=env,
                                    capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("clip passed", result.stdout)
