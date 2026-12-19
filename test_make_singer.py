"""Check the generated vowel cycles in memory without replacing the sound bank."""

import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import make_singer as singer


class VowelTests(unittest.TestCase):
    @patch("make_singer.instrument", return_value=np.arange(64, dtype=np.int8))
    def test_header_commit_preserves_previous_bank_on_io_failure(self, _):
        with TemporaryDirectory() as temp, patch.object(singer, "__file__", str(Path(temp) / "gen.py")):
            target = Path(temp) / "singer_bank.h"
            target.write_bytes(b"previous")
            for where in ("make_singer._write_header", "make_singer.Path.replace"):
                with patch(where, side_effect=OSError("disk")), self.assertRaises(OSError):
                    singer.write_bank([])
                self.assertEqual(target.read_bytes(), b"previous")
                self.assertEqual(list(Path(temp).iterdir()), [target])
            singer.write_bank([])
            self.assertIn(b"static const int8_t singer_bank[9]", target.read_bytes())
            self.assertEqual(list(Path(temp).iterdir()), [target])

    @patch("make_singer.post")
    def test_query_must_match_all_notes_and_rests_before_pitch_editing(self, post):
        frames = singer.PAUSE + len(singer.KEYS) * (singer.LENGTH + singer.PAUSE)
        self.assertEqual(frames, 760)
        for query in ({}, {"f0": []}, {"f0": None}, {"f0": [440] * (frames - 1)},
                      {"f0": [440] * (frames + 1)}, {"f0": [None] * frames}):
            with self.subTest(length=len(query.get("f0") or [])):
                post.reset_mock()
                post.side_effect = [json.dumps(query)]
                with self.assertRaisesRegex(ValueError, "鼻歌用の音源.*音程"):
                    singer.render("mock")
                self.assertEqual(post.call_count, 1)

    @patch("make_singer.post")
    def test_complete_score_is_tuned_and_synthesized(self, post):
        frames = singer.PAUSE + len(singer.KEYS) * (singer.LENGTH + singer.PAUSE)
        wav = io.BytesIO()
        samples = np.arange(frames * 256, dtype=np.int16)
        singer.wavfile.write(wav, singer.RATE, samples)
        post.side_effect = [json.dumps({"f0": [0] * frames}), wav.getvalue()]
        np.testing.assert_array_equal(singer.render("mock"), samples)
        pitch = post.call_args.args[3]["f0"]
        for index, hz in enumerate(singer.HERTZ):
            self.assertAlmostEqual(pitch[singer.PAUSE + index*(singer.LENGTH + singer.PAUSE)], hz)
        self.assertEqual(pitch[-1], 0)

    def test_align_first_then_fill_missing_middle_and_edge_cycles(self):
        cycle = np.sin(np.arange(singer.CYCLE) * 2*np.pi/singer.CYCLE)
        silent = np.zeros_like(cycle)
        frames = np.array([silent, 400*cycle, silent, np.roll(800*cycle, 17), silent])
        aligned = singer.align_vowels(frames)
        np.testing.assert_allclose(aligned, np.outer([400, 400, 600, 800, 800], cycle), atol=1e-8)

    def test_missing_cycle_does_not_produce_a_silent_note(self):
        start = singer.PAUSE * 256
        samples = 8000 * np.sin(2 * np.pi * 440 * np.arange(24000) / singer.RATE)
        center = start + round(7 * 192 * singer.RATE / singer.BOARD_RATE)
        samples[center-240:center+240] = 0
        with np.errstate(divide="raise", invalid="raise"):
            result = singer.instrument(samples, start, 440)
        self.assertEqual(result.dtype, np.int8)
        vowels = result[singer.ATTACK:].reshape(singer.FRAMES, singer.CYCLE)
        self.assertTrue(np.all(np.max(np.abs(vowels), axis=1) > 10))

    @patch("make_singer.Path.open")
    def test_bad_source_identifies_note_before_opening_bank(self, open_file):
        with self.assertRaisesRegex(ValueError, "音源 1.*MIDI 59.*母音"):
            singer.write_bank(np.zeros(24000))
        open_file.assert_not_called()

    @patch("make_singer.Path.open")
    @patch("make_singer.instrument", side_effect=[np.zeros(64), ValueError("母音")])
    def test_late_failure_also_preserves_bank(self, instrument, open_file):
        with self.assertRaisesRegex(ValueError, "音源 2.*MIDI 61"):
            singer.write_bank(np.zeros(1))
        open_file.assert_not_called()
