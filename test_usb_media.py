"""Exercise media transfers with a fake board, no speaker or serial access."""

from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import usb_media
import usb_probe


def frame(*, playing=False, done=0, tune=None, has_score=False):
    return SimpleNamespace(playing=playing, done=done, flags=0, tune=tune, has_score=has_score)


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "test.wav"
        device = patch("usb_media.Board")
        self.device = device.start()
        self.addCleanup(device.stop)
        self.board = self.device.return_value

    def command(self, *args):
        with patch("usb_probe.selected_port", return_value="COM8"), redirect_stdout(io.StringIO()):
            return usb_probe.main(list(args))

    def test_exported_stereo_wav_plays_once(self):
        voice = (np.sin(2 * np.pi * 440 * np.arange(44100) / 44100) * 30000).astype(np.int16)
        wavfile.write(self.file, 44100, np.column_stack((voice, voice)))
        self.board.read.side_effect = [frame(playing=True), frame(done=65535),
                                       frame(playing=True, done=65535), frame(done=0)]
        self.assertEqual(self.command("--play", str(self.file)), 0)
        self.device.assert_called_once_with("COM8")
        self.board.send_voice.assert_called_once()
        pcm = self.board.send_voice.call_args.args[0]
        self.assertEqual(len(pcm), 8 * 1024)
        samples = np.frombuffer(pcm, np.uint8)[128:128+7813].astype(float)-128
        self.assertEqual(np.argmax(abs(np.fft.rfft(samples))), 440)
        self.board.close.assert_called_once()

    def test_invalid_silent_or_overlong_input_does_not_open_board(self):
        for data in [np.zeros(48000, np.int16), np.zeros(48000*13, np.int16), np.zeros(40, np.uint8)]:
            wavfile.write(self.file, 48000, data)
            self.assertEqual(self.command("--play", str(self.file)), 1)
        self.file.write_bytes(b"wrong")
        self.assertEqual(self.command("--play", str(self.file)), 1)
        self.device.assert_not_called()

    def test_midi_uses_original_pitch_and_rests_from_a_replay(self):
        from score import midi_file, original
        target = self.file.with_suffix(".mid")
        notes = [(3, 10, 70), (15, 8, 75)]
        tune = dict(phase=2, diagnostic=False, notes=notes, shift=-12)
        self.board.read.side_effect = [frame(has_score=True), frame(tune=dict(tune, diagnostic=True)),
                                       frame(playing=True, tune=tune)]
        self.assertEqual(self.command("--replay-midi", str(target)), 0)
        self.assertEqual(target.read_bytes(), midi_file(original(notes)))
        self.board.replay_score.assert_called_once()
        self.board.close.assert_called_once()
        self.assertEqual(self.command("--replay-midi", str(target)), 1)
        self.device.assert_called_once()

    def test_missing_or_interrupted_replay_does_not_save(self):
        target = self.file.with_suffix(".mid")
        for responses in ([frame()], [frame(has_score=True), OSError("USB")]):
            self.board.read.side_effect = responses
            self.assertEqual(self.command("--replay-midi", str(target)), 1)
            self.assertFalse(target.exists())

    @patch("usb_media.prepare_wav", return_value=b"a"*1024)
    @patch("usb_media.time.monotonic", side_effect=[0, 0, 1, 20])
    def test_missing_completion_is_an_error_and_releases_board(self, clock, prepare):
        self.board.read.return_value = frame()
        self.assertEqual(self.command("--play", str(self.file)), 1)
        self.board.send_voice.assert_called_once()
        self.board.close.assert_called_once()
