"""Offline script checks, without loading a model or opening a serial port."""

from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

import rehearsal


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.csv = Path(directory) / "台本.csv"
        self.factory = self.enterContext(patch("rehearsal.Hearing"))
        self.decode = self.factory.return_value.transcribe
        self.input = self.enterContext(patch("rehearsal.microphone_input", return_value=(b"wire", "")))

    def run_script(self, data, *args):
        self.csv.write_text(data, encoding="utf-8-sig")
        with redirect_stdout(io.StringIO()) as out:
            code = rehearsal.main([str(self.csv), *args])
        return code, out.getvalue()

    def test_weighted_character_error_excludes_unreadable_audio(self):
        for a, b, errors in [("まえ", "前", 2), ("abc", "ab", 1), ("a", "abc", 2),
                             ("abc", "acb", 2), ("", "", 0), ("", "c", 1)]:
            self.assertEqual(rehearsal.edit_distance(a, b), errors)
        data = "wav,expect\n1.wav,あ\n2.wav,サンタもん\n3.wav,無効な例"
        self.decode.side_effect = ["あ！い", "さんたもん", RuntimeError()]
        code, text = self.run_script(data)
        self.assertEqual(code, 1)
        self.assertIn("文字誤り率 100.0%", text)
        self.assertIn("16.7%（1/6）", text)
        self.decode.side_effect = [RuntimeError()]
        self.assertNotIn("文字誤り率", self.run_script("wav,expect\na.wav,無効")[1])

    def test_only_declared_spellings_accepted_and_scored(self):
        data = "wav,expect,alias,alias\n1.wav,三回,3回,さんかい\n2.wav,雪,,\n"
        self.decode.side_effect = ["３回", "雪"]
        self.assertEqual(self.run_script(data)[0], 0)
        self.decode.side_effect = ["さんかい？", "雪"]
        code, text = self.run_script(data)
        self.assertEqual(code, 0)
        self.assertIn("正解「さんかい」", text)
        self.assertIn("0.0%（0/5）", text)
        self.decode.side_effect = ["4回", "雪"]
        self.assertEqual(self.run_script(data)[0], 1)
        self.assertEqual(self.run_script("wav,expect,alias\n1.wav,雪,？！")[0], 2)
        self.assertEqual(self.run_script("wav,expect\n1.wav,雪,ゆき")[0], 2)

    @patch("rehearsal.time.perf_counter_ns", side_effect=[0, 700_000_000, 900_000_000, 1_800_000_000])
    def test_matching_text_can_exceed_time_budget(self, clock):
        self.decode.return_value = "雪"
        code, out = self.run_script("wav,expect\n1.wav,雪\n2.wav,雪", "--max-ms", "700")
        self.assertEqual(code, 1)
        self.assertIn("合格 1/2", out)
        self.assertIn("3行目　一致（時間超過", out)
        self.assertIn("平均 800.0ms、最長 900.0ms", out)
        self.assertIn("0.0%（0/2）", out)
        for value in ("nan", "inf", "0", "-1"):
            with self.assertRaises(SystemExit), patch("sys.stderr", io.StringIO()):
                self.run_script("", "--max-ms", value)

    def test_noise_is_reproducible_and_meets_target_before_quantisation(self):
        import numpy as np
        from audio_check import _compress
        from hearing import _ULAW
        signal = 1800 * np.sin(2*np.pi*200*np.arange(8000)/8000)
        wire = bytes(_compress(int(v)) for v in signal)
        decoded = _ULAW[np.frombuffer(wire, np.uint8)]
        for target in (0, 10, 20):
            mixed = rehearsal.noisy_input(wire, target)
            self.assertEqual(mixed, rehearsal.noisy_input(wire, target))
            noise = _ULAW[np.frombuffer(mixed, np.uint8)] - decoded
            self.assertAlmostEqual(20*np.log10(decoded.std()/noise.std()), target, delta=.4)
        self.assertEqual(rehearsal.noisy_input(bytes(8000), 0), bytes(8000))

    def test_noise_trial_compares_original_and_only_reuses_model(self):
        self.decode.side_effect = ["雪", "駅"]
        code, text = self.run_script("wav,expect\n1.wav,雪", "--snr-db", "5")
        self.assertEqual(code, 1)
        self.assertIn("合格 1/1", text)
        self.assertIn("目標S/N比 5dB", text)
        self.assertIn("合格 0/1", text)
        self.factory.assert_called_once()
        self.assertEqual(self.decode.call_args_list[0], call(b"wire"))
        self.assertNotEqual(self.decode.call_args_list[1], call(b"wire"))
        for value in ("inf", "nan", "61", "-21"):
            with self.assertRaises(SystemExit), patch("sys.stderr", io.StringIO()):
                self.run_script("", "--snr-db", value)

    def test_json_uses_only_row_numbers_and_scores(self):
        import json
        data = "wav,expect,alias\nfamily.wav,private,alternative"
        self.decode.side_effect = ["private", "secret"]
        code, text = self.run_script(data, "--json", "--snr-db", "12")
        self.assertEqual(code, 1)
        report = json.loads(text)
        for hidden in ("private", "family.wav", "secret", "alternative", self.csv.name):
            self.assertNotIn(hidden, json.dumps(report, ensure_ascii=False))
        clean, noisy = report["batches"]
        self.assertFalse(report["ok"])
        self.assertEqual(clean["passed"], 1)
        self.assertEqual(clean["cer"], 0)
        self.assertEqual(noisy["snr_db"], 12)
        self.assertEqual(noisy["rows"][0]["line"], 2)
        self.assertGreater(noisy["cer"], 0)
        self.assertIsNotNone(noisy["mean_ms"])

    def test_json_errors_hide_exception_messages_and_exclude_failed_audio(self):
        import json
        data = "wav,expect\nfamily.wav,private"
        self.input.side_effect = OSError("family.wav")
        code, text = self.run_script(data, "--json")
        self.assertEqual(code, 1)
        self.assertNotIn("family", text)
        batch = json.loads(text)["batches"][0]
        self.assertIsNone(batch["cer"])
        self.assertIsNone(batch["mean_ms"])
        self.assertTrue(batch["rows"][0]["failed"])
        self.factory.side_effect = RuntimeError("family/secret")
        code, text = self.run_script(data, "--json")
        self.assertEqual(code, 2)
        self.assertNotIn("family", text)
        self.assertEqual(json.loads(text)["error"], "setup")

    def test_load_local_model_once_and_continue_after_missing_file(self):
        data = 'wav,expect\n1.wav,さんたもん\nmissing.wav,こんにちは\n\n2.wav,"妖精,サンタもん"\n'
        self.input.side_effect = [(b"a", ""), FileNotFoundError(), (b"b", "")]
        self.decode.side_effect = ["サンタモン！", "妖精 サンタもん"]
        code, out = self.run_script(data)
        self.assertEqual(code, 1)
        self.assertIn("3行目　音源を", out)
        self.assertIn("5行目　一致", out)
        self.assertIn("合格 2/3 件", out)
        self.factory.assert_called_once_with()
        self.assertEqual(self.decode.call_args_list, [call(b"a"), call(b"b")])
        self.input.assert_called_with(self.csv.parent / "2.wav")

    def test_invalid_script_fails_before_loading_private_audio(self):
        for data in ("", "wav,expect\n", "wav,expect\na.wav,\n", "wav,expect\na.mp3,音\n",
                     'wav,expect\na.wav,"台本\n', "wav,expect\n//host/share/test.wav,音"):
            self.assertEqual(self.run_script(data)[0], 2)
        self.factory.assert_not_called()
        self.input.assert_not_called()

    def test_success_mismatch_and_model_failure_are_distinct(self):
        data = "wav,expect\n1.wav,今日は？"
        self.decode.side_effect = ["今日は！", "明日は？", RuntimeError(), ""]
        self.assertEqual(self.run_script(data)[0], 0)
        self.assertIn("不一致", self.run_script(data)[1])
        self.assertIn("認識に失敗", self.run_script(data)[1])
        self.assertEqual(self.run_script(data)[0], 1)
        self.factory.side_effect = FileNotFoundError()
        self.assertEqual(self.run_script(data)[0], 2)
