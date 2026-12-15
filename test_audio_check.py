"""Exercise the two audio conversions without speech synthesis or a model."""

from contextlib import redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

import numpy as np

import audio_check
import doctor


class SignalTests(unittest.TestCase):
    def test_cli_exercises_real_converters(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = doctor.main(["--only", "audio", "--json"])
        result = json.loads(output.getvalue())["checks"]["audio"]
        self.assertEqual(code, 0, result)
        # Half a second at 7812.5 Hz occupies a fractional number of samples.
        self.assertAlmostEqual(audio_check.playback(), 440, delta=.2)
        self.assertIn("マイク入力変換 440.0 Hz", result["detail"])

    def test_codec_is_signed_and_saturates(self):
        self.assertEqual([audio_check._compress(value) for value in (0, -32768, 32767)],
                         [255, 0, 128])

    @patch("board.convert_voice", return_value=bytes([128]) * 5120)
    def test_silence_identifies_playback_stage(self, _):
        ok, detail = audio_check.audio()
        self.assertFalse(ok)
        self.assertIn("USB再生変換を確認", detail)
        self.assertIn("音量", detail)
        self.assertIn("マイク入力変換 440.0", detail)

    @patch("hearing._prepare")
    def test_missing_and_wrong_rate_input(self, prepare):
        for samples, hint in [(None, "16000"), (np.zeros(100), "16000"),
                              (.5 * np.sin(np.arange(16000) * 2*np.pi*220/16000), "220.0 Hz")]:
            with self.subTest(hint=hint):
                prepare.return_value = samples
                ok, detail = audio_check.audio()
                self.assertFalse(ok)
                self.assertIn("マイク入力変換を確認", detail)
                self.assertIn(hint, detail)
