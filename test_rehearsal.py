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
