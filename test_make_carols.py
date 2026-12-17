"""Render synthetic song fixtures without contacting VOICEVOX."""

import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import make_carols as songs


def fake_vocal(frames, *, silence=False, missing=0, rate=24000):
    time = np.arange(frames * 256 - missing) / rate
    samples = np.sin(2 * np.pi * 440 * time) * (0 if silence else 7600)
    data = io.BytesIO()
    wavfile.write(data, rate, samples.astype(np.int16))
    return data.getvalue()


class BellMixTests(unittest.TestCase):
    def test_bells_duck_under_singing_and_return_during_rest(self):
        second = songs.RATE
        voice = np.zeros(2 * second)
        start, end = second // 4, second
        voice[start:end] = .3 * np.sin(2*np.pi*440*np.arange(end-start)/second)
        original = voice.copy()
        gain = songs.bell_gain(voice)
        self.assertEqual(len(gain), len(voice))
        np.testing.assert_array_equal(voice, original)
        np.testing.assert_array_equal(gain[:start], 1)
        self.assertLess(gain[start + second//20], .52)
        self.assertGreaterEqual(gain.min(), .5)
        self.assertLess(gain[end + second//20], .7)
        self.assertGreater(gain[-1], .99)
        self.assertLess(np.max(np.abs(np.diff(gain))), .002)

    def test_quiet_background_and_partial_block_are_unchanged(self):
        samples = np.full(311, .001)
        np.testing.assert_array_equal(songs.bell_gain(samples), np.ones(len(samples)))


class RenderTests(unittest.TestCase):
    @patch("make_carols.post")
    def test_reject_bad_or_short_voice_before_mixing(self, post):
        frames = 36 + 40 * 20 + 35
        query = json.dumps({"f0": [440] * frames})
        for raw in (fake_vocal(frames, silence=True), fake_vocal(frames, missing=256),
                    fake_vocal(frames, rate=16000), b"invalid"):
            with self.subTest(length=len(raw)), self.assertRaisesRegex(ValueError, "スパークガレージ"):
                post.side_effect = [query, raw]
                songs.render("mock", 93.75, songs.PIECES[0])
        post.side_effect = [json.dumps({"f0": []})]
        with self.assertRaisesRegex(ValueError, "音程データ"):
            songs.render("mock", 93.75, songs.PIECES[0])

    @patch("make_carols.post")
    def test_reject_missing_pitch_during_written_notes_before_synthesis(self, post):
        frames = 36 + 40 * 20 + 35
        for pitch in ([0] * frames, [440] * 36 + [0] * (frames - 36), [None] * frames, None):
            with self.subTest(pitch=str(pitch)[:10]), self.assertRaisesRegex(ValueError, "音程"):
                post.side_effect = [json.dumps({"f0": pitch})]
                songs.render("mock", 93.75, songs.PIECES[0])

    @patch("make_carols.post")
    def test_reject_click_tiny_signal_and_intro_only_before_amplification(self, post):
        frames = 36 + 40 * 20 + 35
        query = json.dumps({"f0": [440] * frames})
        for mode in ("click", "whisper", "intro", "dc"):
            pcm = np.zeros(frames * 256, dtype=np.int16)
            if mode == "click":
                pcm[0] = 1
            if mode == "whisper":
                pcm[::2] = 5
            if mode == "intro":
                pcm[:36*256:2] = 15000
            if mode == "dc":
                pcm[36*256:] = 9000
            wav = io.BytesIO()
            wavfile.write(wav, songs.RATE, pcm)
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "歌唱区間"):
                post.side_effect = [query, wav.getvalue()]
                songs.render("mock", 93.75, songs.PIECES[0])

    @patch("make_carols.post")
    def test_missing_pitch_in_middle_phrase_stops_before_synthesis(self, post):
        # SPARK has 15 beats of notes and one beat of rest before phrase 2.
        frames = 36 + 40 * 20 + 35
        start = 36 + 16 * 20
        pitch = [440] * frames
        pitch[start:start+12*20] = [0] * (12*20)
        post.return_value = json.dumps({"f0": pitch})
        with self.assertRaisesRegex(ValueError, "スパークガレージ.*歌唱区間 2.*音程"):
            songs.render("mock", 93.75, songs.PIECES[0])
        self.assertEqual(post.call_count, 1)

    @patch("make_carols.bell")
    @patch("make_carols.post")
    def test_one_silent_phrase_is_not_masked_by_the_rest_or_bells(self, post, bell):
        frames = 36 + 64 * 12 + 35
        _, pcm = wavfile.read(io.BytesIO(fake_vocal(frames)))
        pcm = pcm.copy()
        pcm[(36+32*12)*256:] = 2000  # Constant offset throughout the second phrase.
        data = io.BytesIO()
        wavfile.write(data, songs.RATE, pcm)
        post.side_effect = [json.dumps({"f0": [440] * frames}), data.getvalue()]
        with self.assertRaisesRegex(ValueError, "ジングルベル.*歌唱区間 2.*歌声"):
            songs.render("mock", 93.75, songs.PIECES[1])
        bell.assert_not_called()

    @patch("make_carols.post")
    def test_valid_synthesis_preserves_expected_duration_and_headroom(self, post):
        frames = 36 + 64 * 12 + 35
        pitch = [0] * 36 + [440, 440, 0] * 256 + [0] * 35
        post.side_effect = [json.dumps({"f0": pitch}), fake_vocal(frames)]
        samples = songs.render("mock", 93.75, songs.PIECES[1])
        self.assertEqual(samples.dtype, np.int16)
        self.assertEqual(len(samples), frames * 256)
        self.assertGreater(np.max(samples), 1000)
        self.assertLessEqual(np.max(abs(samples.astype(int))), 30200)

    @patch.object(songs.LOCAL, "open")
    @patch("make_carols.render")
    def test_failed_second_song_does_not_replace_first(self, render, request):
        request.return_value = io.BytesIO(b'{"frame_rate":93.75}')
        render.side_effect = [np.zeros(50, dtype=np.int16), OSError("engine")]
        with TemporaryDirectory() as folder, patch.object(songs, "OUTPUT", Path(folder)):
            paths = [Path(folder) / f"{part[0].stem}.wav" for part in songs.PIECES]
            for path in paths:
                path.write_bytes(b"original")
            with self.assertRaises(OSError):
                songs.render_all("mock")
            for path in paths:
                self.assertEqual(path.read_bytes(), b"original")

    @patch.object(songs.LOCAL, "open")
    @patch("make_carols.render", return_value=np.arange(16, dtype=np.int16))
    def test_partial_write_of_second_song_leaves_both_originals(self, render, request):
        request.return_value = io.BytesIO(b'{"frame_rate":93.75}')
        with TemporaryDirectory() as folder, patch.object(songs, "OUTPUT", Path(folder)):
            paths = [Path(folder) / f"{part[0].stem}.wav" for part in songs.PIECES]
            for path in paths:
                path.write_bytes(b"original")

            def write(path, rate, samples):
                path.write_bytes(b"partial")
                if path.name == paths[1].name:
                    raise OSError("no space")

            with patch.object(wavfile, "write", write), self.assertRaisesRegex(OSError, "no space"):
                songs.render_all("mock")
            self.assertCountEqual(Path(folder).iterdir(), paths)
            for path in paths:
                self.assertEqual(path.read_bytes(), b"original")

    @patch.object(songs.LOCAL, "open")
    @patch("make_carols.render", return_value=np.arange(16, dtype=np.int16))
    def test_locked_second_file_rolls_back_new_or_replaced_first_song(self, render, request):
        replace = Path.replace
        for existing in (False, True):
            request.return_value = io.BytesIO(b'{"frame_rate":93.75}')
            with self.subTest(existing=existing), TemporaryDirectory() as folder, patch.object(
                    songs, "OUTPUT", Path(folder)):
                first, second = [Path(folder) / f"{part[0].stem}.wav" for part in songs.PIECES]
                if existing:
                    first.write_bytes(b"old first")
                second.write_bytes(b"old second")

                def locked(path, target):
                    if target == second:
                        self.assertEqual(first.read_bytes()[:4], b"RIFF")
                        raise PermissionError("locked")
                    return replace(path, target)

                with patch.object(Path, "replace", locked), self.assertRaises(PermissionError):
                    songs.render_all("mock")
                self.assertCountEqual(Path(folder).iterdir(), [first, second] if existing else [second])
                if existing:
                    self.assertEqual(first.read_bytes(), b"old first")
                self.assertEqual(second.read_bytes(), b"old second")
