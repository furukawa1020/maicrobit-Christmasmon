"""Test clip packing and release checks without running a compiler or flashing."""

from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import build


class ClipTests(unittest.TestCase):
    def test_budget_matches_actual_packed_size_for_odd_and_even_sample_counts(self):
        with TemporaryDirectory() as folder, patch.object(build, "ROOT", Path(folder)):
            (build.ROOT / "voices").mkdir()
            for frames in (127, 130, 2400, 2401):
                with self.subTest(frames=frames):
                    build.wavfile.write(build.clip_path("effect"), 24000, np.zeros(frames, np.int16))
                    self.assertEqual(build.packed_size("effect"), len(build.encode(build.make_clip("effect"))))

    @patch.object(build, "CLIPS", ("quiet", "theme"))
    @patch("build.packed_size", side_effect=[2, build.FLASH_SIZE - 1])
    @patch("build.pack_clips")
    @patch("build.subprocess.run")
    def test_excess_stops_before_writing_headers_or_invoking_compiler(self, run, pack, _):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "容量"):
            build.build()
        run.assert_not_called()
        pack.assert_not_called()
        self.assertIn(str(build.FLASH_SIZE + 1), output.getvalue())
        self.assertLess(output.getvalue().index("theme.wav"), output.getvalue().index("quiet.wav"))

    @patch("build.clip_path", return_value=Path("missing.wav"))
    def test_missing_file_reports_clip_name(self, _):
        with self.assertRaisesRegex(ValueError, "bad.wav"):
            build.packed_size("bad")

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
