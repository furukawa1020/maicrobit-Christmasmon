"""Simulate failed imports and verify one real child process with NumPy."""

from contextlib import redirect_stdout
import io
import json
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import doctor
import import_check


class ImportTests(unittest.TestCase):
    @patch("import_check.import_module")
    def test_only_checks_the_entry_point_without_loading_a_model(self, load):
        entry = Mock()
        load.return_value = SimpleNamespace(load_model=entry)
        self.assertEqual(import_check.verify("whisper"), 0)
        entry.assert_not_called()
        load.return_value = SimpleNamespace()
        self.assertEqual(import_check.verify("whisper"), 12)
        load.side_effect = OSError("DLL")
        self.assertEqual(import_check.verify("torch"), 11)
        load.side_effect = ModuleNotFoundError()
        self.assertEqual(import_check.verify("silero_vad"), 10)

    @patch.dict(import_check.REQUIRED, {"numpy": "frombuffer"}, clear=True)
    def test_numpy_child_and_json_output(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = doctor.main(["--only", "imports", "--json"])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 0, report)
        self.assertTrue(report["checks"]["imports"]["ok"])

    @patch("import_check.subprocess.run")
    def test_hung_and_failed_children_are_identified_independently(self, run):
        run.side_effect = [SimpleNamespace(returncode=0), SimpleNamespace(returncode=10),
                           SimpleNamespace(returncode=11), SimpleNamespace(returncode=12),
                           subprocess.TimeoutExpired("probe", 45), SimpleNamespace(returncode=44),
                           SimpleNamespace(returncode=0)]
        ok, detail = import_check.imports()
        self.assertFalse(ok)
        for hint in ("scipy.signal", "torch", "DLL", "openai-whisper", "torchaudio", "45秒",
                     "onnxruntime", "終了コード 44"):
            self.assertIn(hint, detail)
        for invocation in run.call_args_list:
            self.assertEqual(invocation.kwargs["timeout"], 45)
            self.assertIn("-B", invocation.args[0])
