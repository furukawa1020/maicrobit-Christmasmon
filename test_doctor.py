"""The preflight check must not open serial ports or generate speech."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
from zipfile import ZipFile

import doctor


def write_checkpoint(path):
    with ZipFile(path, "w") as archive:
        archive.writestr("archive/data.pkl", b"not a real pickle")
        archive.writestr("archive/data/0", b"tensor")


@patch("doctor.find_spec", return_value=True)
class ModelTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        home = patch.object(Path, "home", return_value=root)
        home.start()
        self.addCleanup(home.stop)
        cache = root / ".cache" / "whisper"
        cache.mkdir(parents=True)
        self.base = cache / "base.pt"
        self.small = cache / "small.pt"

    def test_either_model_is_sufficient(self, _):
        self.assertFalse(doctor.recognition()[0])
        for path in (self.base, self.small):
            with self.subTest(name=path.name):
                write_checkpoint(path)
                ok, detail = doctor.recognition()
                self.assertTrue(ok)
                self.assertIn(path.name, detail)
                path.unlink()

    def test_partial_downloads(self, _):
        self.base.touch()
        write_checkpoint(self.small)
        self.small.write_bytes(self.small.read_bytes()[:-32])
        ok, detail = doctor.recognition()
        self.assertFalse(ok)
        self.assertIn("base.pt は空", detail)
        self.assertIn("small.pt はモデルが破損", detail)
        self.assertIn("再ダウンロード", detail)

    def test_present_but_incomplete_second_model(self, _):
        write_checkpoint(self.base)
        with ZipFile(self.small, "w") as archive:
            archive.writestr("archive/data.pkl", b"metadata")
            archive.writestr("archive/data/0", b"")
        ok, detail = doctor.recognition()
        self.assertFalse(ok)
        self.assertIn("small.pt", detail)
        self.assertNotIn("base.pt", detail)
        write_checkpoint(self.small)
        self.assertTrue(doctor.recognition()[0])


class SongTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.spark = self.root / "spark.wav"
        self.bells = self.root / "b.wav"
        directory = patch.object(doctor, "SONG_DIR", self.root)
        directory.start()
        self.addCleanup(directory.stop)

    def write_wav(self, path, rate=24000, channels=1, width=2, frames=32):
        with wave.open(str(path), "wb") as wav:
            wav.setparams((channels, width, rate, 0, "NONE", ""))
            wav.writeframes(bytes(frames * channels * width))

    def test_missing_and_damaged_songs_reported_together(self):
        self.spark.write_bytes(b"not a WAV")
        ok, detail = doctor.songs()
        self.assertFalse(ok)
        self.assertIn("スパークガレージの星", detail)
        self.assertIn("spark.wav", detail)
        self.assertIn("読み取れません", detail)
        self.assertIn("ジングルベル", detail)
        self.assertIn("b.wav", detail)
        self.assertIn("ファイルがありません", detail)

    def test_reject_bad_format_or_empty_data(self):
        self.write_wav(self.spark)
        for kwargs in (dict(rate=16000), dict(channels=2), dict(width=1), dict(frames=0)):
            with self.subTest(**kwargs):
                self.write_wav(self.bells, **kwargs)
                ok, detail = doctor.songs()
                self.assertFalse(ok)
                self.assertNotIn("spark.wav", detail)
                self.assertIn("b.wav", detail)
                self.assertIn("音声データ" if "frames" in kwargs else "16ビット", detail)

    def test_truncated_last_frame(self):
        self.write_wav(self.spark)
        self.write_wav(self.bells)
        self.assertTrue(doctor.songs()[0])
        self.spark.write_bytes(self.spark.read_bytes()[:-1])
        ok, detail = doctor.songs()
        self.assertFalse(ok)
        self.assertIn("途中", detail)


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
                write_checkpoint(cache / "base.pt")
                exe.touch()
                self.assertTrue(doctor.recognition()[0])
                self.assertTrue(doctor.voice()[0])
