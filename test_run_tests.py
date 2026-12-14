"""Check suite selection without invoking other test runners recursively."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import run_tests


class RunnerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = io.StringIO()
        patchers = [patch.object(run_tests, "ROOT", self.root),
                    patch("run_tests.shutil.which", return_value="gcc"),
                    patch("run_tests.subprocess.run")]
        for item in patchers:
            self.addCleanup(item.stop)
        _, self.which, self.run_mock = [item.start() for item in patchers]

    def invoke(self, *args):
        with redirect_stdout(self.output), redirect_stderr(self.output):
            run_tests.main(list(args))

    def test_python_only_needs_neither_gcc_nor_output_directory(self):
        self.which.return_value = None
        self.invoke("--only", "python")
        self.which.assert_not_called()
        self.assertFalse((self.root / "build").exists())
        self.run_mock.assert_called_once()
        self.assertIn("unittest", self.run_mock.call_args.args[0])

    def test_multiple_c_targets_run_once_each(self):
        self.invoke("--only", "mimic", "--only", "pitch", "--only", "mimic")
        commands = [item.args[0] for item in self.run_mock.call_args_list]
        self.assertEqual(len(commands), 4)
        for index, suite in enumerate(("pitch", "mimic")):
            build, execute = commands[2*index:2*index+2]
            self.assertIn(f"test_{suite}.c", build)
            self.assertEqual(execute, [self.root / "build" / f"test_{suite}.exe"])
            self.assertEqual(build[-1], execute[0])

    def test_default_runs_everything(self):
        self.invoke()
        self.assertEqual(self.run_mock.call_count, 9)
        self.assertIn("unittest", self.run_mock.call_args_list[0].args[0])
        for invocation in self.run_mock.call_args_list:
            self.assertEqual(invocation.kwargs["cwd"], self.root)
            self.assertTrue(invocation.kwargs["check"])
            self.assertIsNone(invocation.kwargs["timeout"])

    def test_timeout_names_the_step_and_stops_later_tests(self):
        for index, hint in enumerate(("Pythonテスト", "test_motion.c のビルド", "test_motion の実行")):
            with self.subTest(step=hint):
                self.run_mock.reset_mock()
                self.run_mock.side_effect = [None] * index + [subprocess.TimeoutExpired("step", .5)]
                with self.assertRaisesRegex(SystemExit, hint + ".*0.5秒"):
                    self.invoke("--timeout", "0.5")
                self.assertEqual(self.run_mock.call_count, index + 1)
                for invocation in self.run_mock.call_args_list:
                    self.assertEqual(invocation.kwargs["timeout"], .5)

    def test_invalid_timeouts_stop_before_any_test(self):
        for value in ("0", "-1", "nan", "inf"):
            with self.subTest(value=value), self.assertRaises(SystemExit) as error:
                self.invoke("--timeout", value)
            self.assertEqual(error.exception.code, 2)
        self.run_mock.assert_not_called()

    def test_invalid_selection_or_missing_compiler_stops_before_build(self):
        with self.assertRaises(SystemExit):
            self.invoke("--only", "missing")
        self.which.return_value = None
        with self.assertRaisesRegex(SystemExit, "GCC"):
            self.invoke("--only", "singer")
        self.run_mock.assert_not_called()
