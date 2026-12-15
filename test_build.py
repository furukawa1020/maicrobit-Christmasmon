"""Test clip packing and release checks without running a compiler or flashing."""

import unittest
from unittest.mock import patch

import numpy as np

import build


class ClipTests(unittest.TestCase):
    @patch("build.wavfile.read")
    def test_short_effect_has_signal_and_silent_endpoints(self, read):
        for size in (7, 96, 480, 768, 984):
            with self.subTest(size=size):
                signal = 16000 * np.sin(2*np.pi*1300*np.arange(size)/24000)
                read.return_value = 24000, signal.astype(np.int16)
                pcm = build.make_clip("effect")
                self.assertEqual(len(pcm), (size * 125 + 383) // 384 + 512)
                clip = pcm[256:-256]
                self.assertEqual((clip[0], clip[-1]), (128, 128))
                self.assertTrue(np.any(clip != 128))
                self.assertEqual(len(build.encode(pcm)), (len(pcm) + 1)//2)

    @patch("build.wavfile.read")
    def test_clip_too_short_is_identified_by_name(self, read):
        for size in (0, 1, 6):
            with self.subTest(size=size):
                read.return_value = 24000, np.zeros(size, dtype=np.int16)
                with self.assertRaisesRegex(ValueError, "chime.wav.*短すぎ"):
                    build.make_clip("chime")
