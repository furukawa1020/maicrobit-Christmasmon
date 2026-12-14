"""The preflight check must not open serial ports or generate speech."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import doctor


class DoctorTests(unittest.TestCase):
    @patch("board.serial.Serial")
    @patch("board.comports")
    def test_usb_checks_candidates_only(self, ports, serial):
        board = SimpleNamespace(vid=0x0D28, pid=0x0204, serial_number="990412", device="COM3")
        for count in (0, 1, 2):
            ports.return_value = [board] * count
            self.assertEqual(doctor.usb()[0], count == 1)
        serial.assert_not_called()

    @patch("doctor.HTTPConnection")
    def test_tags_stay_local(self, factory):
        conn = factory.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"models": [{"name": doctor.Brain.model}]}).encode()
        self.assertTrue(doctor.ollama()[0])
        factory.assert_called_once_with("127.0.0.1", 11434, timeout=3)
        conn.request.assert_called_once_with("GET", "/api/tags")
        response.read.return_value = b'{"models":[]}'
        self.assertIn("ollama pull", doctor.ollama()[1])
        response.read.return_value = b'{}'
        self.assertNotIn("ollama pull", doctor.ollama()[1])
        conn.request.side_effect = ConnectionRefusedError()
        self.assertIn("接続", doctor.ollama()[1])
        self.assertEqual(conn.close.call_count, 4)

    @patch("doctor.find_spec", return_value=True)
    def test_local_files_without_starting_an_engine(self, _):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            exe = root / "run.exe"
            with patch.object(Path, "home", return_value=root), patch.dict(
                    "os.environ", VOICEVOX_ENGINE_EXE=str(exe)):
                self.assertFalse(doctor.voice()[0])
                self.assertFalse(doctor.recognition()[0])
                cache = root / ".cache" / "whisper"
                cache.mkdir(parents=True)
                (cache / "base.pt").touch()
                exe.touch()
                self.assertTrue(doctor.recognition()[0])
                self.assertTrue(doctor.voice()[0])
