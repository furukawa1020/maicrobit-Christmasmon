"""The preflight check must not open serial ports or generate speech."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import DEFAULT, Mock, patch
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

    def test_crc_detects_damage_that_preserves_the_index(self, find_spec):
        write_checkpoint(self.base)
        write_checkpoint(self.small)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(doctor.main(["--only", "whisper-crc", "--json"]), 0)
        self.assertIn("CRC", json.loads(output.getvalue())["checks"]["whisper-crc"]["detail"])
        find_spec.assert_not_called()
        self.small.write_bytes(self.small.read_bytes().replace(b"tensor", b"tens0r"))
        self.assertTrue(doctor.recognition()[0])
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(doctor.main(["--only", "whisper-crc"]), 1)
        self.assertIn("small.pt", output.getvalue())
        self.assertNotIn("base.pt", output.getvalue())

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


class TorchPairTests(unittest.TestCase):
    @patch("doctor.version")
    def test_explicit_build_and_version_mismatch(self, version):
        for other in ("2.9.1+cu130", "2.10.0+cpu", "2.10.0+cu128"):
            with self.subTest(other=other):
                version.side_effect = ["2.10.0+cu130", other]
                ok, detail = doctor.torch_pair()
                self.assertFalse(ok)
                self.assertIn(other, detail)
                self.assertIn("入れ直して", detail)

    @patch("doctor.version")
    def test_missing_distribution_and_unknown_build(self, version):
        version.side_effect = ["2.10.0+cu130", doctor.PackageNotFoundError("torchaudio")]
        ok, detail = doctor.torch_pair()
        self.assertFalse(ok)
        self.assertIn("torchaudio", detail)
        for first in ("2.10.0", "2.10.0+local"):
            version.side_effect = [first, "2.10.0+cu130"]
            ok, detail = doctor.torch_pair()
            self.assertTrue(ok)
            self.assertIn("判別できません", detail)

    @patch("doctor.version", return_value="2.10.0+cpu")
    def test_same_pair_via_cli(self, _):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(doctor.main(["--only", "torch"]), 0)
        self.assertIn("版と種類が一致", output.getvalue())


class GuiTests(unittest.TestCase):
    def test_missing_tk_reports_installation_step(self):
        with patch.dict("sys.modules", {"tkinter": None}):
            ok, detail = doctor.gui()
        self.assertFalse(ok)
        self.assertIn("インストーラー", detail)

    def test_tcl_initialization_error_is_distinct(self):
        tk = Mock(TclError=RuntimeError)
        tk.Tcl.side_effect = RuntimeError("bad init.tcl")
        with patch.dict("sys.modules", {"tkinter": tk}):
            ok, detail = doctor.gui()
        self.assertFalse(ok)
        self.assertIn("TCL_LIBRARY", detail)
        tk.Tk.assert_not_called()

    def test_gui_cli_checks_without_creating_a_window(self):
        output = io.StringIO()
        tk = Mock(TkVersion=8.6, ttk=SimpleNamespace(__name__="tkinter.ttk"))
        tk.Tcl.return_value.eval.return_value = "8.6.12"
        with patch.dict("sys.modules", {"tkinter": tk}), redirect_stdout(output):
            self.assertEqual(doctor.main(["--only", "gui"]), 0)
        self.assertIn("8.6.12", output.getvalue())
        tk.Tk.assert_not_called()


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

    def test_song_signal_reports_both_problems_and_keeps_default_fast(self):
        self.write_signal(self.spark, [375] * 32)
        self.write_signal(self.bells, [0] * 4091 + [32767] * 8 + [0])
        self.assertTrue(doctor.songs()[0])
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(doctor.main(["--only", "song-signal", "--json"]), 1)
        result = json.loads(output.getvalue())["checks"]["song-signal"]
        self.assertFalse(result["ok"])
        self.assertIn("spark.wav）無音", result["detail"])
        self.assertIn("b.wav）振幅", result["detail"])

    def test_song_signal_allows_an_isolated_peak(self):
        for path in (self.spark, self.bells):
            self.write_signal(path, [10, 32767, -10, 0])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(doctor.main(["--only", "song-signal"]), 0)

    def test_truncated_last_frame(self):
        self.write_wav(self.spark)
        self.write_wav(self.bells)
        self.assertTrue(doctor.songs()[0])
        self.spark.write_bytes(self.spark.read_bytes()[:-1])
        ok, detail = doctor.songs()
        self.assertFalse(ok)
        self.assertIn("途中", detail)

    def write_signal(self, path, values):
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(struct.pack(f"<{len(values)}h", *values))

    @patch("make_voice.LINES", {"hello": None, "shake1": None})
    @patch("banter.LINES", {"hey": None})
    def test_clip_quality_reports_all_problems_including_chunk_boundary(self):
        (self.root / "banter").mkdir()
        self.write_signal(self.root / "hello.wav", [0] * 4096)
        self.write_signal(self.root / "banter/hey.wav", [0] * 4092 + [-32768] * 8)
        ok, detail = doctor.clips()
        self.assertFalse(ok)
        self.assertIn("hello.wav は無音", detail)
        self.assertIn("shake1.wav はファイルがありません", detail)
        self.assertIn("banter/hey.wav は振幅", detail)

    @patch("make_voice.LINES", {"hello": None})
    @patch("banter.LINES", {})
    def test_isolated_peak_does_not_fail_clip_check(self):
        self.write_signal(self.root / "hello.wav", [0, 32767, 0, -32768, 0])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(doctor.main(["--only", "clips"]), 0)


class CommandTests(unittest.TestCase):
    def setUp(self):
        checks = patch.multiple(doctor, usb=DEFAULT, recognition=DEFAULT,
                                voice=DEFAULT, ollama=DEFAULT, songs=DEFAULT)
        self.checks = checks.start()
        self.addCleanup(checks.stop)
        for name, check in self.checks.items():
            check.return_value = (True, f"{name} 正常")
        self.output = io.StringIO()

    def test_all_checks_by_default(self):
        with redirect_stdout(self.output):
            self.assertEqual(doctor.main([]), 0)
        for check in self.checks.values():
            check.assert_called_once_with()
        self.assertEqual(self.output.getvalue().count("[OK]"), 5)

    @patch("doctor.time")
    def test_wait_only_repeats_failures_and_prints_final_json_once(self, clock):
        clock.monotonic.return_value = 100
        self.checks["ollama"].side_effect = [(False, "停止中"), (False, "準備中"), (True, "完了")]
        self.checks["usb"].side_effect = [(False, "待機中"), (True, "接続")]
        with redirect_stdout(self.output):
            self.assertEqual(doctor.main(["--wait", "5", "--json"]), 0)
        report = json.loads(self.output.getvalue())
        self.assertEqual(report["checks"]["ollama"], {"ok": True, "detail": "完了"})
        self.assertEqual(self.checks["usb"].call_count, 2)
        self.checks["voice"].assert_called_once()
        self.assertEqual(clock.sleep.call_count, 2)

    @patch("doctor.time")
    def test_wait_deadline_keeps_last_failure(self, clock):
        clock.monotonic.return_value = 0
        clock.sleep.side_effect = lambda delay: setattr(clock.monotonic, "return_value",
                                                        clock.monotonic.return_value + delay)
        self.checks["usb"].side_effect = [(False, "待機中"), (False, "未接続")]
        with redirect_stdout(self.output):
            self.assertEqual(doctor.main(["--only", "usb", "--wait", "1"]), 1)
        self.assertEqual(self.output.getvalue().count("[要確認]"), 1)
        self.assertIn("未接続", self.output.getvalue())
        self.assertEqual(clock.monotonic.return_value, 1)
        self.checks["ollama"].assert_not_called()

    def test_invalid_wait_does_not_run_any_check(self):
        with redirect_stderr(self.output), self.assertRaises(SystemExit) as error:
            doctor.main(["--wait", "-1"])
        self.assertEqual(error.exception.code, 2)
        self.checks["usb"].assert_not_called()

    def test_only_usb_does_not_contact_ollama(self):
        self.checks["ollama"].return_value = (False, "停止中")
        with redirect_stdout(self.output):
            self.assertEqual(doctor.main(["--only", "usb"]), 0)
        self.checks["usb"].assert_called_once_with()
        for name in ("ollama", "recognition", "voice", "songs"):
            self.checks[name].assert_not_called()
        self.assertIn("[OK] USB", self.output.getvalue())

    def test_multiple_selections_run_once_and_share_status(self):
        self.checks["recognition"].return_value = (False, "未導入")
        with redirect_stdout(self.output):
            code = doctor.main(["--only", "whisper", "--only", "voicevox", "--only", "whisper"])
        self.assertEqual(code, 1)
        self.checks["recognition"].assert_called_once_with()
        self.checks["voice"].assert_called_once_with()
        self.assertIn("[要確認] Whisper", self.output.getvalue())
        self.assertIn("[OK] VOICEVOX", self.output.getvalue())

    def test_invalid_selection_does_not_run_checks(self):
        with redirect_stderr(self.output), self.assertRaises(SystemExit) as error:
            doctor.main(["--only", "typo"])
        self.assertEqual(error.exception.code, 2)
        for check in self.checks.values():
            check.assert_not_called()

    def test_json_success_has_stable_keys_and_no_extra_output(self):
        with redirect_stdout(self.output):
            code = doctor.main(["--json"])
        self.assertEqual(code, 0)
        report = json.loads(self.output.getvalue())
        self.assertIs(report["ok"], True)
        self.assertEqual(set(report["checks"]), {"usb", "whisper", "voicevox", "ollama", "songs"})
        self.assertEqual(report["checks"]["whisper"], {"ok": True, "detail": "recognition 正常"})

    def test_json_has_only_selected_checks_and_matches_failure_code(self):
        reason = '「モデル」がありません。\n"ollama pull" を確認'
        self.checks["ollama"].return_value = (False, reason)
        with redirect_stdout(self.output):
            code = doctor.main(["--only", "songs", "--json", "--only", "ollama"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(self.output.getvalue()), {
            "ok": False,
            "checks": {
                "songs": {"ok": True, "detail": "songs 正常"},
                "ollama": {"ok": False, "detail": reason},
            },
        })
        self.checks["usb"].assert_not_called()


class DoctorTests(unittest.TestCase):
    @patch.dict("os.environ", SANTA_PORT="com7", SANTA_SERIAL="")
    @patch("board.serial.Serial")
    @patch("board.microbit_ports", return_value=["COM3", "COM7"])
    def test_usb_uses_the_same_port_as_the_app(self, ports, serial):
        ok, detail = doctor.usb()
        self.assertTrue(ok)
        self.assertIn("COM7", detail)
        ports.return_value = ["COM3"]
        self.assertFalse(doctor.usb()[0])
        serial.assert_not_called()

    @patch.dict("os.environ", SANTA_PORT="", SANTA_SERIAL="")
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
