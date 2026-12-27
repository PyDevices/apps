# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check recorder startup when the board can't create a worker thread."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch


class EyeCameraRecorder(unittest.TestCase):
    def setUp(self):
        from apps.eyecam.hw import board

        self.preview = SimpleNamespace(w=1920, h=1080, external=False)
        storage = SimpleNamespace(next_video=lambda: "recording.mp4")
        self.mic = SimpleNamespace(readinto=Mock(return_value=64), close=Mock())
        self.writer = Mock()
        self.recorder = board.Recorder(self.preview, storage, lambda: self.mic, None)
        self.recorder.prepare = Mock()
        self.recorder._enc = Mock()
        self.recorder.size = (1920, 1072)
        self.enterContext(patch.dict(sys.modules, avmp4mux=SimpleNamespace(Writer=Mock(return_value=self.writer))))
        self.enterContext(patch.object(board.time, "ticks_ms", return_value=0, create=True))
        self.stack_size = self.enterContext(patch.object(board._thread, "stack_size", return_value=0))
        self.start_thread = self.enterContext(patch.object(board._thread, "start_new_thread"))

    def test_sound_stack_failure_keeps_recording_with_sound_on_video_thread(self):
        self.start_thread.side_effect = [1, OSError("can't create thread")]

        self.assertTrue(self.recorder.start(1))
        self.assertTrue(self.recorder.recording)
        self.assertTrue(self.preview.external)
        self.assertTrue(self.recorder._sound_done)
        self.assertIsNone(self.recorder.why)
        self.writer.close.assert_not_called()
        self.mic.close.assert_not_called()
        self.assertEqual(self.start_thread.call_args_list, [call(self.recorder._loop, ()), call(self.recorder._sound_loop, ())])
        self.assertEqual(self.stack_size.call_args_list, [call(16 * 1024), call(8 * 1024), call(0)])

    def test_video_stack_failure_closes_resources_and_allows_retry(self):
        self.start_thread.side_effect = OSError("can't create thread")

        self.assertFalse(self.recorder.start(1))
        self.assertFalse(self.recorder.recording)
        self.assertFalse(self.preview.external)
        self.assertTrue(self.recorder._thread_done)
        self.assertTrue(self.recorder._sound_done)
        self.assertIn("smaller video size", self.recorder.why)
        self.assertIsNone(self.recorder._mp4)
        self.assertIsNone(self.recorder._mic)
        self.writer.close.assert_called_once_with()
        self.mic.close.assert_called_once_with()
        self.start_thread.assert_called_once_with(self.recorder._loop, ())

        self.start_thread.side_effect = [1, 2]
        self.assertTrue(self.recorder.start(1))
        self.assertTrue(self.recorder.recording)
        self.assertFalse(self.recorder._sound_done)
        self.assertIsNone(self.recorder.why)
