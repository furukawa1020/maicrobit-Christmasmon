"""Check suite selection without invoking other test runners recursively."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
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

    def test_invalid_selection_or_missing_compiler_stops_before_build(self):
        with self.assertRaises(SystemExit):
            self.invoke("--only", "missing")
        self.which.return_value = None
        with self.assertRaisesRegex(SystemExit, "GCC"):
            self.invoke("--only", "singer")
        self.run_mock.assert_not_called()
