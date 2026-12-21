"""Exercise media transfers with a fake board, no speaker or serial access."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave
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

    @patch("usb_probe.selected_port")
    @patch("hearing.Hearing")
    def test_transcribe_is_local_explicit_and_receives_selected_mic_bytes(self, hearing, port):
        data = np.zeros((16000, 2), np.int16)
        data[4500:7000, 1] = 600*np.sin(2*np.pi*240*np.arange(2500)/16000)
        wavfile.write(self.file, 16000, data)
        wire, warning = usb_media.microphone_input(self.file, .25, .5, "right")
        self.assertIsInstance(wire, bytes)
        self.assertEqual((len(wire), warning), (4000, ""))
        args = ["--check-mic-wav", str(self.file), "--transcribe", "--start", ".25", "--duration", ".5"]
        recognizer = hearing.return_value
        recognizer.model_name = "small"
        recognizer.transcribe.return_value = "サンタもんなのだ"
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(usb_probe.main(args + ["--channel", "left"]), 1)
            hearing.assert_not_called()
            self.assertEqual(usb_probe.main(args + ["--channel", "right"]), 0)
            recognizer.transcribe.assert_called_once_with(wire)
            self.assertIn("認識結果（small）「サンタもんなのだ」", output.getvalue())
            recognizer.transcribe.return_value = ""
            recognizer.last_hint = "声を聞き取れません"
            self.assertEqual(usb_probe.main(args), 1)
            self.assertIn(recognizer.last_hint, output.getvalue())
            hearing.side_effect = RuntimeError("model missing")
            self.assertEqual(usb_probe.main(args), 1)
            self.assertIn("model missing", output.getvalue())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            usb_probe.main(["--transcribe"])
        port.assert_not_called()

    @patch("hearing.Hearing")
    def test_expect_accepts_kana_and_width_but_keeps_different_words_and_numbers(self, hearing):
        data = np.zeros(8000, np.int16)
        data[3000:5000] = 600*np.sin(2*np.pi*240*np.arange(2000)/8000)
        wavfile.write(self.file, 8000, data)
        args = ["--check-mic-wav", str(self.file), "--expect"]
        self.assertEqual(self.command(*args, "　？！"), 1)
        hearing.assert_not_called()
        recognizer = hearing.return_value
        recognizer.transcribe.return_value = "妖精、サンタモン! ３．５秒。"
        self.assertEqual(self.command(*args, "妖精 さんたもん、3.5秒"), 0)
        self.assertEqual(self.command(*args, "陽性 ｻﾝﾀﾓﾝ 3.5秒"), 1)
        self.assertEqual(self.command(*args, "妖精 さんたもん 35秒"), 1)
        self.assertEqual(self.command(*args, "妖精 さんたもん -3.5秒"), 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            usb_probe.main(["--expect", "サンタもん"])
        self.device.assert_not_called()

    def test_auto_channel_rescues_cancellation_and_ignores_dc(self):
        tone = np.zeros(8000, np.int16)
        tone[2500:4500] = 4200*np.sin(2*np.pi*225*np.arange(2000)/8000)
        for left, right, expected, hint in [
                (tone, -tone, tone, "左を自動"),
                (np.full_like(tone, 12000), tone, tone, "右を自動"),
                (tone, 2*tone, 1.5*tone, "")]:
            wavfile.write(self.file, 8000, np.column_stack((left, right)))
            _, mono, warning = usb_media._read_mono(self.file, 0, None, "auto")
            np.testing.assert_array_equal(mono, expected)
            if hint:
                self.assertIn(hint, warning)
            else:
                self.assertFalse(warning)
            for mode in ("--check-wav", "--check-mic-wav"):
                self.assertEqual(self.command(mode, str(self.file), "--channel", "auto"), 0)
        self.device.assert_not_called()

    def test_integer_pcm32_preserves_sign_and_fractional_levels(self):
        data = np.array([-2**31, -65537, -1, 0, 1, 2**31-1], np.int32)
        wavfile.write(self.file, 24000, data)
        _, signal, _ = usb_media._read_mono(self.file, 0, None, "mix")
        np.testing.assert_array_equal(signal*65536, data)
        stereo = np.zeros((16000, 2), np.int32)
        stereo[5000:11000, 1] = 3e8*np.sin(2*np.pi*275*np.arange(6000)/16000)
        wavfile.write(self.file, 16000, stereo)
        args = [str(self.file), "--channel", "right", "--start", ".25", "--duration", ".5"]
        for mode in ("--check-mic-wav", "--check-wav"):
            self.assertEqual(self.command(mode, *args), 0)
        wavfile.write(self.file, 16000, stereo.astype(np.float32))
        self.assertEqual(self.command("--check-wav", *args), 1)
        self.device.assert_not_called()

    def test_microphone_report_names_only_edges_with_continuing_sound(self):
        audio = np.zeros(8003, np.int16)
        audio[:480] = 500*np.sin(2*np.pi*220*np.arange(480)/8000)
        audio[-1] = 20000
        for value, side, other in ((audio, "冒頭", "末尾"), (audio[::-1], "末尾", "冒頭")):
            wavfile.write(self.file, 8000, value)
            report = usb_media.check_microphone_wav(self.file)[1]
            self.assertIn(side+"まで音が", report)
            self.assertNotIn(other, report)
        self.assertEqual(usb_media._mic_edges(bytes(4000)), "")
        self.assertEqual(usb_media._mic_edges(bytes(range(256))), "")

    def test_microphone_band_energy_separates_vibration_and_voice(self):
        t = np.arange(8000)/8000
        for hz, band, warn in [(40, "10〜70Hz", True), (250, "80〜3400Hz", False)]:
            wavfile.write(self.file, 8000, (500 + 3500*np.sin(2*np.pi*hz*t)).astype(np.int16))
            detail = usb_media.check_microphone_wav(self.file)[1]
            self.assertIn(band+" 100%", detail)
            self.assertEqual("机の振動" in detail, warn)
        self.assertEqual(usb_media._spectrum_report(bytes(800)), "")
        self.assertEqual(usb_media._spectrum_report(bytes(600)), "")

    def test_mic_level_percentiles_and_db_difference_ignore_dc_and_constant_blocks(self):
        tone = np.sin(2*np.pi*200*np.arange(4000)/8000)
        wavfile.write(self.file, 8000, (1500 + np.r_[tone*500, tone*5000]).astype(np.int16))
        _, detail = usb_media.check_microphone_wav(self.file)
        self.assertIn("dBFS", detail)
        self.assertAlmostEqual(float(detail.split("差 ")[1].split("dB")[0]), 20, delta=.3)
        wavfile.write(self.file, 8000, np.full(8000, 1200, np.int16))
        _, detail = usb_media.check_microphone_wav(self.file)
        self.assertIn("無音または一定値", detail)
        self.assertNotIn("dB", detail)
        self.assertIn("40ミリ秒", usb_media._level_report(bytes(300)))
        self.assertIn("下位10%点 無音", usb_media._level_report(bytes(320) + b"\x40\x80"*800))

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

    def test_pcm24_signed_extremes_stereo_selection_and_transfer(self):
        def save24(data):
            with wave.open(str(self.file), "wb") as source:
                source.setparams((data.shape[1], 3, 16000, 0, "NONE", ""))
                octets = data.astype("<i4").view(np.uint8).reshape(-1, 4)
                source.writeframes(octets[:, :3].tobytes())

        edges = np.array([[-8388608], [-513], [-1], [0], [1], [8388607]])
        save24(edges)
        _, samples, _ = usb_media._read_mono(self.file, 0, None, "mix")
        np.testing.assert_array_equal(samples, edges[:, 0] / 256)
        voice = np.zeros(16000, np.int32)
        voice[8000:12000] = 10000 * np.sin(2*np.pi*220*np.arange(4000)/16000)
        save24(np.column_stack((np.zeros_like(voice), voice * 256)))
        args = [str(self.file), "--channel", "right", "--start", ".25", "--duration", ".75"]
        for mode in ("--check-wav", "--check-mic-wav"):
            self.assertEqual(self.command(mode, *args), 0)
        self.device.assert_not_called()
        self.board.read.side_effect = [frame(), frame(done=1)]
        self.assertEqual(self.command("--play", *args), 0)
        wavfile.write(self.file, 16000, voice[4000:].astype(np.int16))
        self.assertEqual(self.board.send_voice.call_args.args[0], usb_media.prepare_wav(self.file))

    def test_warn_about_partial_cancellation_not_dc_or_pan(self):
        left = (np.sin(2*np.pi*440*np.arange(16000)/16000)*16000).astype(np.int16)
        quiet = np.zeros_like(left)
        for right in (left, quiet, quiet + 100):
            wavfile.write(self.file, 16000, np.column_stack((left, right)))
            self.assertNotIn("打ち消し", usb_media.check_wav(self.file))
        right = np.rint(-.9 * left).astype(np.int16) + 5000
        wavfile.write(self.file, 16000, np.column_stack((left, right)))
        self.assertIn("--channel left", usb_media.check_wav(self.file))
        self.assertIn("--channel right", usb_media.check_microphone_wav(self.file)[1])
        self.assertNotIn("打ち消し", usb_media.check_wav(self.file, channel="right"))
        wavfile.write(self.file, 16000, np.column_stack((left, -left)))
        with self.assertRaisesRegex(ValueError, "--channel left"):
            usb_media.check_wav(self.file)

    def test_select_either_channel_of_cancelled_stereo(self):
        tone = (np.sin(2*np.pi*440*np.arange(16000)/16000)*14000).astype(np.int16)
        wavfile.write(self.file, 16000, np.column_stack((tone, -tone)))
        self.assertEqual(self.command("--check-wav", str(self.file)), 1)
        self.assertEqual(self.command("--check-wav", str(self.file), "--channel", "left"), 0)
        self.device.assert_not_called()
        self.board.read.side_effect = [frame(), frame(done=1)]
        self.assertEqual(self.command("--play", str(self.file), "--channel", "right"), 0)
        pcm = self.board.send_voice.call_args.args[0]
        wavfile.write(self.file, 16000, -tone)
        self.assertEqual(pcm, usb_media.prepare_wav(self.file))
        self.assertEqual(self.command("--check-wav", str(self.file), "--channel", "left"), 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.command("--mic", "--channel", "mix")

    def test_invalid_silent_or_overlong_input_does_not_open_board(self):
        for data in [np.zeros(48000, np.int16), np.zeros(48000*13, np.int16), np.zeros(40, np.uint8)]:
            wavfile.write(self.file, 48000, data)
            self.assertEqual(self.command("--play", str(self.file)), 1)
        self.file.write_bytes(b"wrong")
        self.assertEqual(self.command("--play", str(self.file)), 1)
        self.device.assert_not_called()

    def test_dc_and_silent_after_quantization_never_transfer(self):
        tiny = np.rint(np.sin(2*np.pi*440*np.arange(24000)/24000)*4).astype(np.int16)
        for signal, error in ((np.full(24000, 2000, np.int16), "一定値"), (tiny, "本体用")):
            wavfile.write(self.file, 24000, signal)
            with self.assertRaisesRegex(ValueError, error):
                usb_media.check_wav(self.file)
            self.assertEqual(self.command("--play", str(self.file)), 1)
        self.device.assert_not_called()

    @patch("usb_probe.selected_port")
    def test_preview_uses_quantized_sound_without_ramps_or_padding(self, selected):
        target = self.file.with_name("preview.wav")
        t = np.arange(24000) / 24000
        raw = (np.sin(2*np.pi*440*t)*9000 + np.sin(2*np.pi*8000*t)*14000).astype(np.int16)
        wavfile.write(self.file, 24000, raw)
        args = ["--check-wav", str(self.file), "--preview", str(target), "--duration", ".5"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(usb_probe.main(args), 0)
            rate, data = wavfile.read(target)
            self.assertEqual((rate, data.dtype, data.ndim), (24000, np.int16, 1))
            self.assertAlmostEqual(len(data), 12000, delta=4)
            self.assertEqual(np.argmax(abs(np.fft.rfft(data))), 220)
            original = target.read_bytes()
            self.assertEqual(usb_probe.main(args), 1)
            self.assertEqual(target.read_bytes(), original)
        selected.assert_not_called()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.command("--play", str(self.file), "--preview", str(target))
        self.device.assert_not_called()

    @patch("usb_probe.selected_port")
    @patch("hearing.Hearing")
    def test_offline_microphone_gate_and_clipping(self, hearing, selected):
        voice = np.zeros((16000 * 11, 2), np.int16)
        voice[16000:24000, 1] = 1200 * np.sin(2 * np.pi * 220 * np.arange(8000) / 16000)
        wavfile.write(self.file, 16000, voice)
        args = ["--check-mic-wav", str(self.file)]
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(usb_probe.main(args), 1)
            self.assertIn("10秒", output.getvalue())
            args += ["--start", ".75", "--duration", "1", "--channel"]
            self.assertEqual(usb_probe.main(args + ["left"]), 1)
            self.assertIn("声の区間", output.getvalue())
            self.assertEqual(usb_probe.main(args + ["right"]), 0)
            self.assertIn("認識に渡せる区間 1.00 秒", output.getvalue())
            voice[16000:24000, 1] = np.sign(voice[16000:24000, 1]) * 32767
            wavfile.write(self.file, 16000, voice)
            self.assertEqual(usb_probe.main(args + ["right"]), 1)
            self.assertIn("音割れの兆候あり", output.getvalue())
        selected.assert_not_called()
        hearing.assert_not_called()
        self.device.assert_not_called()

    @patch("usb_probe.selected_port")
    def test_preview_of_memory_only_mic_conversion_excludes_long_silence(self, selected):
        voice = np.zeros(32000, np.int16)
        voice[12000:16000] = 900 * np.sin(2*np.pi*225*np.arange(4000)/8000)
        wavfile.write(self.file, 8000, voice)
        target = self.file.with_name("input.wav")
        args = ["--check-mic-wav", str(self.file), "--preview", str(target)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(usb_probe.main(args), 0)
            rate, data = wavfile.read(target)
            self.assertEqual((rate, data.ndim, data.dtype), (16000, 1, np.int16))
            self.assertTrue(8000 < len(data) < 32000)
            hz = np.argmax(abs(np.fft.rfft(data))) * rate / len(data)
            self.assertAlmostEqual(hz, 225, delta=1)
            original = target.read_bytes()
            self.assertEqual(usb_probe.main(args), 1)
            self.assertEqual(target.read_bytes(), original)
            wavfile.write(self.file, 8000, np.zeros(2000, np.int16))
            silent = self.file.with_name("silent.wav")
            self.assertEqual(usb_probe.main([*args[:-1], str(silent)]), 1)
            self.assertFalse(silent.exists())
        selected.assert_not_called()
        self.device.assert_not_called()

    def test_check_wav_warns_at_the_selected_boundaries_only(self):
        data = np.zeros((16000, 2), np.int16)
        data[4000:8000, 0] = 12000*np.cos(2*np.pi*220*np.arange(4000)/8000)
        data[:, 1] = np.roll(data[:, 0], 800)
        wavfile.write(self.file, 8000, data)
        original = self.file.read_bytes()
        for start, duration, expected in [(0, 1, "終端"), (.5, 1, "始端"), (.5, .5, "始端と終端")]:
            detail = usb_media.check_wav(self.file, start=start, duration=duration, channel="left")
            self.assertIn(expected + "に大きな段差", detail)
        self.assertNotIn("段差", usb_media.check_wav(self.file, start=.5, duration=1, channel="right"))
        self.assertNotIn("段差", usb_media.check_wav(self.file))
        self.assertEqual(original, self.file.read_bytes())
        self.device.assert_not_called()

    def test_replay_wav_keeps_rests_and_pitch_without_overwriting(self):
        self.assertEqual(self.command("--replay-wav", str(self.file.with_suffix(".mp3"))), 1)
        self.device.assert_not_called()
        tune = dict(phase=2, diagnostic=False, notes=[(4, 10, 69), (20, 5, 72)], shift=-12)
        self.board.read.side_effect = [
            frame(has_score=True), frame(tune=dict(tune, diagnostic=True, notes=[(0, 10, 90)])),
            frame(playing=True, tune=tune)]
        self.assertEqual(self.command("--replay-wav", str(self.file)), 0)
        rate, data = wavfile.read(self.file)
        self.assertEqual((rate, data.shape), (44100, (22050,)))
        tick = rate // 50
        self.assertFalse(data[:4*tick].any())
        self.assertFalse(data[14*tick:20*tick].any())
        note = data[4*tick:14*tick]
        self.assertEqual(np.argmax(abs(np.fft.rfft(note))) * rate / len(note), 440)
        original = self.file.read_bytes()
        self.assertEqual(self.command("--replay-wav", str(self.file)), 1)
        self.assertEqual(self.file.read_bytes(), original)
        self.device.assert_called_once()
        self.board.replay_score.assert_called_once()
        self.board.close.assert_called_once()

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

    def test_csv_replay_keeps_unshifted_pitch_and_leading_rests(self):
        target = self.file.with_suffix(".csv")
        self.assertEqual(self.command("--replay-csv", str(self.file)), 1)
        self.device.assert_not_called()
        tune = dict(phase=2, diagnostic=False, notes=[(4, 10, 69), (20, 5, 72)], shift=-12)
        diagnostic = dict(tune, diagnostic=True, notes=[(0, 9, 77)])
        self.board.read.side_effect = [frame(has_score=True), frame(tune=diagnostic), frame(tune=tune)]
        self.assertEqual(self.command("--replay-csv", str(target)), 0)
        lines = target.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[1:], ["主旋律,ラ4,69,80.000,200.000", "主旋律,ド5,72,400.000,100.000"])
        self.assertEqual(self.command("--replay-csv", str(target)), 1)
        self.device.assert_called_once()
        self.board.replay_score.assert_called_once()
        self.board.close.assert_called_once()

    def test_interrupted_csv_capture_creates_no_file(self):
        target = self.file.with_suffix(".csv")
        self.board.read.side_effect = [frame(has_score=True), OSError("USB")]
        self.assertEqual(self.command("--replay-csv", str(target)), 1)
        self.assertFalse(target.exists())
        self.board.close.assert_called_once()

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

    def test_play_reads_only_selected_stereo_segment_of_long_song(self):
        rate = 16000
        samples = np.zeros((16 * rate, 2), np.int16)
        start = int(13.25 * rate)
        samples[start:start+8000, 1] = (np.sin(2*np.pi*330*np.arange(8000)/rate)*20000).astype(np.int16)
        wavfile.write(self.file, rate, samples)
        self.board.read.side_effect = [frame(), frame(done=1)]
        code = self.command("--play", str(self.file), "--start", "13.25", "--duration", ".5")
        self.assertEqual(code, 0)
        wavfile.write(self.file, rate, samples[start:start+8000])
        expected = usb_media.prepare_wav(self.file)
        self.board.send_voice.assert_called_once_with(expected)

    def test_play_start_without_duration_uses_remainder(self):
        signal = (np.sin(2*np.pi*440*np.arange(24000)/24000)*15000).astype(np.int16)
        wavfile.write(self.file, 24000, signal)
        tail = usb_media.prepare_wav(self.file, start=.75)
        wavfile.write(self.file, 24000, signal[-6000:])
        self.assertEqual(tail, usb_media.prepare_wav(self.file))

    def test_invalid_intervals_never_open_board(self):
        wavfile.write(self.file, 8000, np.arange(8000, dtype=np.int16))
        for start, duration in (("-1", "1"), ("1", ".1"), (".25", ".8"), ("nan", "1"),
                                ("0", "inf"), ("1e308", "1"), ("0", "0"), ("0", ".000001")):
            with self.subTest(start=start, duration=duration):
                self.assertEqual(self.command("--play", str(self.file), "--start", start,
                                              "--duration", duration), 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.command("--mic", "--start", "0")
        self.device.assert_not_called()

    @patch("usb_probe.microbit_devices")
    @patch("usb_probe.selected_port")
    def test_check_wav_reports_padded_time_without_usb(self, selected, devices):
        samples = (np.sin(2*np.pi*440*np.arange(24000)/24000)*15000).astype(np.int16)
        wavfile.write(self.file, 24000, np.tile(samples, 20))
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(usb_probe.main(["--check-wav", str(self.file), "--start", "15",
                                             "--duration", ".5"]), 0)
        self.assertIn("5/96 ブロック", output.getvalue())
        self.assertIn("0.66 秒", output.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(usb_probe.main(["--check-wav", str(self.file)]), 1)
            wavfile.write(self.file, 24000, np.zeros(2400, np.int16))
            self.assertEqual(usb_probe.main(["--check-wav", str(self.file)]), 1)
        selected.assert_not_called()
        devices.assert_not_called()
        self.device.assert_not_called()
