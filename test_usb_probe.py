"""Test the optional USB inspection command without opening a port."""

from contextlib import redirect_stdout
import io
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import usb_probe


def mic_report(level=30, threshold=300, clip=None):
    if clip is None:
        clip = len(usb_probe.NAMES) - 1
    return f"SANTAMON4 mic=1 lvl={level}/{threshold} clip={clip}\r\n".encode()


class ProbeTests(unittest.TestCase):
    def setUp(self):
        selected = patch("usb_probe.selected_port", return_value="COM4")
        self.selected = selected.start()
        self.addCleanup(selected.stop)
        serial = patch("usb_probe.serial.Serial")
        self.serial = serial.start()
        self.addCleanup(serial.stop)
        self.stream = self.serial.return_value
        self.stream.write.return_value = 1

    @patch("usb_probe.Board")
    def test_corrupt_packet_candidates_are_counted_even_with_no_missing_numbers(self, factory):
        board = factory.return_value
        def packets():
            for seq in range(150):
                if seq == 50:
                    board.damaged_frames += 2
                yield SimpleNamespace(seq=seq)
        board.read.side_effect = packets()
        code, text = self.probe("--stream")
        self.assertEqual(code, 1)
        self.assertIn("チェックサムの異常 2 件", text)
        self.assertIn("連番の欠落 0", text)

    @patch("usb_probe.time.perf_counter")
    @patch("usb_probe.Board")
    def test_stream_reports_typical_delays_as_well_as_maximum(self, factory, clock):
        factory.return_value.read.side_effect = [SimpleNamespace(seq=i) for i in range(150)]
        times = [0]
        for gap in [20]*130 + [40]*10 + [55]*8 + [120]:
            times.append(times[-1]+gap/1000)
        clock.side_effect = times
        code, text = self.probe("--stream")
        self.assertEqual(code, 0)
        self.assertIn("中央値 20.0 ミリ秒", text)
        self.assertIn("95%点 55.0 ミリ秒", text)
        self.assertIn("40ミリ秒超 9 回", text)

    @patch("usb_probe.Board")
    def test_mic_stream_clipping_requires_consecutive_valid_samples(self, factory):
        for interruption, expected in (("none", 1), ("gap", 0), ("playing", 0)):
            def packet(i):
                seq = i + (interruption == "gap" and i >= 22)
                audio = b"\x00\x80"*80 if 20 <= i < 25 else bytes((50+i%20, 222))*80
                return SimpleNamespace(seq=seq, audio=audio, playing=interruption == "playing" and i == 22,
                                       flags=1, mic=True, tune=None)
            factory.return_value.read.side_effect = [packet(i) for i in range(150)]
            code, text = self.probe("--mic-stream")
            self.assertEqual(code, expected)
            self.assertEqual("100ミリ秒連続で音割れ" in text, expected == 1)

    @patch("usb_probe.Board")
    def test_stream_levels_only_use_eligible_audio(self, factory):
        packets = []
        for i in range(150):
            audio = bytes((0, 128))*80 if i < 30 else bytes((255, 253+i%2))*80
            packets.append(SimpleNamespace(seq=i, audio=audio, playing=i<30, tune=None, mic=True, flags=1))
        factory.return_value.read.side_effect = packets
        code, text = self.probe("--mic-stream")
        self.assertEqual(code, 0)
        self.assertIn("余裕 66.2dB", text)
        self.assertIn("下位10%点 -78.3dBFS", text)
        self.assertIn("とても小さい", text)
        self.assertIn("無音", usb_probe._stream_levels([0]*50, 0))

    def probe(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = usb_probe.main(list(args))
        return code, output.getvalue()

    @patch("usb_probe.Board")
    def test_chat_frames_wrap_and_measure_separate_gaps(self, factory):
        board = factory.return_value
        board.read.side_effect = [None] + [SimpleNamespace(seq=(65534+i) % 65536) for i in range(150)]
        code, text = self.probe("--stream")
        self.assertEqual(code, 0)
        self.assertIn("欠落 0", text)
        factory.assert_called_once_with("COM4")
        board.close.assert_called_once()
        # Two gaps of 3 and 1 frame, without reading any microphone content.
        board.read.side_effect = [SimpleNamespace(seq=i) for i in range(154) if i not in (1, 2, 3, 8)]
        code, text = self.probe("--stream")
        self.assertEqual(code, 1)
        self.assertIn("連番の欠落 4", text)
        self.assertIn("60 ミリ秒", text)
        self.serial.assert_not_called()

    @patch("usb_probe.time.perf_counter")
    @patch("usb_probe.Board")
    def test_stream_reports_late_arrivals_separately_from_lost_frames(self, factory, clock):
        for delay, expected in ((.05, 0), (.25, 1)):
            board = factory.return_value
            board.read.side_effect = [SimpleNamespace(seq=i) for i in range(150)]
            clock.side_effect = [.02 * i + (delay if i >= 42 else 0) for i in range(150)]
            code, text = self.probe("--stream")
            self.assertEqual(code, expected)
            self.assertIn("連番の欠落 0", text)
            self.assertIn(f"150ミリ秒以上 {expected} 回", text)
            self.assertIn(f"最大 {round(delay * 1000 + 20)} ミリ秒", text)
        self.assertIn("受信が遅れ", text)

    @patch("usb_probe.time")
    @patch("usb_probe.Board")
    def test_stream_stops_on_timeout_repeat_reset_or_disconnect(self, factory, clock):
        board = factory.return_value
        for values, hint in (([2, 2], "重複"), ([101, 0], "不連続"), ([None, None], "時間切れ")):
            clock.monotonic.side_effect = [0, .1, .2, 5]
            board.read.side_effect = [None if v is None else SimpleNamespace(seq=v) for v in values]
            code, text = self.probe("--stream")
            self.assertEqual(code, 1)
            self.assertIn(hint, text)
        clock.monotonic.side_effect = [0, 0]
        board.read.side_effect = OSError("USB")
        self.assertEqual(self.probe("--stream")[0], 1)
        self.assertEqual(board.close.call_count, 4)

    @patch("usb_probe.Board")
    def test_mic_stream_distinguishes_frozen_samples_from_live_input(self, factory):
        board = factory.return_value
        def packet(i, audio, **mode):
            return SimpleNamespace(seq=i, audio=audio, **dict(
                dict(mic=True, playing=False, flags=1, tune=None), **mode))

        moving = [bytes([i, 255])*80 for i in range(150)]
        for signal, mode, hint in [
                (moving, dict(mic=False), "OFF"),
                (moving, dict(playing=True), "再生中"),
                (moving, dict(tune={"phase": 2}), "マイク有効 0"),
                (moving, dict(flags=9), "マイク有効 0"),
                ([b"\x7f\xff"*80]*150, {}, "固定値"),
                ([b"\x81"*160]*150, {}, "固定値"),
                ([moving[0]]*150, {}, "同じ波形"),
                ([moving[0]]*149 + [moving[1]], {}, "少なすぎ")]:
            board.read.side_effect = [packet(i, x, **mode) for i, x in enumerate(signal)]
            code, text = self.probe("--mic-stream")
            self.assertEqual(code, 1)
            self.assertIn(hint, text)
        board.read.side_effect = [None] + [packet(i, x, playing=i < 50) for i, x in enumerate(moving)]
        code, text = self.probe("--mic-stream")
        self.assertEqual(code, 0)
        self.assertIn("マイク有効 100", text)
        self.assertIn("波形の変化 98 回", text)
        self.assertEqual(board.close.call_count, 9)
        self.serial.assert_not_called()

    @patch("usb_probe.time.monotonic", side_effect=[0, 1, 6])
    @patch("usb_probe.Board")
    def test_mic_stream_does_not_call_timeout_silence(self, factory, clock):
        factory.return_value.read.return_value = None
        code, text = self.probe("--mic-stream")
        self.assertEqual(code, 1)
        self.assertIn("時間切れ", text)
        self.assertNotIn("固定値", text)
        factory.return_value.close.assert_called_once()

    def test_features_use_only_a_report_request(self):
        self.stream.read_until.return_value = b"SANTAMON4 auto_mute=1 tune=1 id=51\r\n"
        code, text = self.probe()
        self.assertEqual(code, 0)
        self.assertIn("COM4", text)
        self.assertIn("SANTAMON4", text)
        self.assertNotIn("非対応", text)
        self.stream.write.assert_called_once_with(b"?")
        self.stream.read_until.assert_called_once_with(b"\n", size=256)
        self.stream.close.assert_called_once()

    @patch("usb_probe.microbit_devices", return_value=[("COM6", "9904AB")])
    def test_list_does_not_claim_or_filter_ports(self, devices):
        code, text = self.probe("--list")
        self.assertEqual(code, 0)
        self.assertIn("COM6  SANTA_SERIAL=9904AB", text)
        devices.return_value = []
        self.assertEqual(self.probe("--list")[0], 1)
        self.selected.assert_not_called()
        self.serial.assert_not_called()

    def test_old_or_partial_image_gets_firmware_hint(self):
        for identity in [b"ZUNDA2 id=51\n", b"SANTAMON3 auto_mute=1 tune=1\n",
                         b"SANTAMON4 auto_mute=1 tune=10\n"]:
            with self.subTest(identity=identity):
                self.stream.read_until.return_value = identity
                code, text = self.probe()
                self.assertEqual(code, 1)
                self.assertIn("非対応", text)
                self.assertIn(".hex", text)

    def test_invalid_reply_releases_port(self):
        self.stream.read_until.side_effect = [b"SANTAMON4 tune=1", b"SANTAMON4 broken\n"]
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("応答", text)
        self.stream.close.assert_called_once()
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 2)

    def test_duplicate_capabilities_cannot_report_success(self):
        self.stream.read_until.return_value = b"SANTAMON4 tune=0 tune=1 auto_mute=1\r\n"
        self.assertEqual(self.probe()[0], 1)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 2)

    def test_access_error_suggests_closing_chat(self):
        self.serial.side_effect = usb_probe.serial.SerialException("busy")
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("会話画面", text)

    def test_no_candidate_does_not_open_any_port(self):
        self.selected.side_effect = OSError("SANTA_PORT")
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("SANTA_PORT", text)
        self.serial.assert_not_called()

    @patch("usb_probe.time")
    def test_magnet_uses_successive_per_axis_changes(self, clock):
        clock.monotonic.side_effect = [0, 0, .08, .16, .24, .32, .40]
        self.stream.read_until.side_effect = [
            f"SANTAMON4 mag={m}\n".encode() for m in (
                "0,0,0", "10,20,240", "145,155,375", "145,19,375")]
        code, text = self.probe("--magnet")
        self.assertEqual(code, 0)
        self.assertIn("Y軸で 136", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 4)
        self.stream.close.assert_called_once()

    @patch("usb_probe.time")
    def test_magnet_excludes_bad_data_stale_pairs_and_fixed_readings(self, clock):
        for value in ("0,0,0", "1,2,3", "1,2,4916", "1,2"):
            clock.monotonic.side_effect = [0, 0, .08, 9]
            self.stream.read_until.return_value = f"SANTAMON4 mag={value}\n".encode()
            self.assertEqual(self.probe("--magnet")[0], 1)
        clock.monotonic.side_effect = [0, 0, 1, 9]
        self.stream.read_until.side_effect = [b"SANTAMON4 mag=1,2,3\n", b"SANTAMON4 mag=170,2,3\n",
                                               b"SANTAMON4 mag=170,2,3\n"]
        self.assertEqual(self.probe("--magnet")[0], 1)

    @patch("usb_probe.time")
    def test_axes_accepts_any_order_and_counts_each_stable_pose_once(self, clock):
        clock.monotonic.side_effect = [n * .1 for n in range(40)]
        directions = ["0,-1000,0", "0,0,990", "0,0,990", "0,1020,0",
                      "-1005,0,0", "0,0,-1000", "990,0,0"]
        self.stream.read_until.side_effect = [
            f"SANTAMON4 id=199 mg={v}\n".encode() for v in directions for _ in range(3)]
        code, text = self.probe("--axes")
        self.assertEqual(code, 0)
        self.assertEqual(text.count("Z+ を確認"), 1)
        self.assertIn("6/6", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 21)

    @patch("usb_probe.time")
    def test_axes_reports_remaining_directions_after_motion_and_timeout(self, clock):
        clock.monotonic.side_effect = [0, 0, .1, .2, .3, .4, .5, .6, 31]
        values = ["0,0,-1000"] * 3 + ["830,0,0", "980,0,0", "900,0,0", "950,650,0", "990,0,0"]
        self.stream.read_until.side_effect = [f"SANTAMON4 id=51 mg={v}\n".encode() for v in values]
        code, text = self.probe("--axes")
        self.assertEqual(code, 1)
        self.assertIn("未確認の方向は X+、X-、Y+、Y-、Z+", text)
        self.assertNotIn("Z-", text.split("未確認")[-1])

    @patch("usb_probe.time")
    def test_balance_rehearsal_uses_only_read_only_commands(self, clock):
        clock.monotonic.return_value = 0

        def advance(delay):
            clock.monotonic.return_value += delay

        clock.sleep.side_effect = advance
        flat = b"SANTAMON4 id=51 mg=0,0,-1000\n"
        tilt = b"SANTAMON4 id=51 mg=700,0,-700\n"
        self.stream.read_until.side_effect = [flat] * 10 + [tilt] * 10 + [flat] * 10
        code, text = self.probe("--balance")
        self.assertEqual(code, 0)
        self.assertIn("2/3", text)
        self.assertIn("3/3", text)
        self.assertIn("3姿勢を確認", text)
        self.assertTrue(all(item == call(b"?") for item in self.stream.write.call_args_list))
        self.stream.close.assert_called_once()

    @patch("usb_probe.time")
    def test_balance_timeout_and_invalid_sensor_reports(self, clock):
        for data, hint in [(b"id=0 mg=0,0,0", "検出できません"),
                           (b"id=51 mg=0,0", "読み取れません"),
                           (b"id=199 mg=0,0,0", "時間切れ")]:
            with self.subTest(hint=hint):
                clock.monotonic.side_effect = [0, 0, 0, 30]
                self.stream.read_until.return_value = b"SANTAMON4 " + data + b"\n"
                code, text = self.probe("--balance")
                self.assertEqual(code, 1)
                self.assertIn(hint, text)

    def test_melody_uses_result_and_notes_without_triggering_test(self):
        expected = "55,59,62,67"
        for phase, result, notes, code, hint in (
                (0, 1, expected, 0, "4音が一致"), (0, -1, expected, 1, "失敗"),
                (0, 1, "55,59,62,66", 1, "期待値"), (0, 0, "", 1, "結果がありません"),
                (1, 0, "", 1, "処理中"), (0, 1, "55,abc", 1, "読み取れません")):
            with self.subTest(phase=phase, result=result, notes=notes):
                self.stream.write.reset_mock()
                self.stream.read_until.return_value = (
                    f"MELODY phase={phase} test={result} max_us=453 render_us=876 "
                    f"hash=12 shift=0 notes={notes}\r\n").encode()
                actual, text = self.probe("--melody")
                self.assertEqual(actual, code)
                self.assertIn(hint, text)
                if not actual:
                    self.assertIn("453", text)
                    self.assertIn("876", text)
                self.stream.write.assert_called_once_with(b"i")

    @patch("usb_probe.time.sleep")
    def test_mic_excludes_playback_and_uses_each_threshold(self, _):
        self.stream.read_until.side_effect = [mic_report()] * 10 + [
            mic_report(5000, clip=0), mic_report(310, 400), mic_report(300, 290), mic_report(299, 290),
        ] + [mic_report()] * 21
        code, text = self.probe("--mic")
        self.assertEqual(code, 0)
        self.assertIn("最大音量 310", text)
        self.assertIn("2/24", text)
        self.assertIn("再生中の 1 回", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 35)

    @patch("usb_probe.time.sleep")
    def test_mic_distinguishes_background_and_a_single_bump(self, _):
        for levels, reason in [([500] * 35, "環境音との差"),
                               ([30] * 20 + [900] + [30] * 14, "単発"),
                               ([30] * 10 + [400] * 2 + [30] * 23, "入力を検出")]:
            with self.subTest(reason=reason):
                self.stream.read_until.side_effect = [mic_report(value) for value in levels]
                code, text = self.probe("--mic")
                self.assertEqual(code, 0 if reason == "入力を検出" else 1)
                self.assertIn(reason, text)

    @patch("usb_probe.time.sleep")
    def test_mic_off_quiet_and_invalid_samples(self, _):
        cases = [(b"SANTAMON4 mic=0\n", "OFF"), (b"SANTAMON4 mic=1 lvl=abc clip=0\n", "音量情報"),
                 (mic_report(300), "近づいて"), (mic_report(800, clip=2), "止まってから"),
                 (mic_report(100, 0), "準備中")]
        for line, detail in cases:
            with self.subTest(line=line):
                self.stream.read_until.return_value = line
                code, text = self.probe("--mic")
                self.assertEqual(code, 1)
                self.assertIn(detail, text)

    @patch("usb_probe.time.sleep")
    def test_mic_saturation_excludes_playback_and_quiet_stage(self, _):
        def sample(clips, clip=None):
            return mic_report(800, clip=clip).replace(b"\r", f" sat={clips}\r".encode())

        for other, code in ((0, 0), (1, 1)):
            # A low ambient level allows the loud speech to pass the ordinary level test.
            lines = [mic_report().replace(b"\r", b" sat=12\r")] * 10
            self.stream.read_until.side_effect = lines + [
                sample(160, clip=0), sample(10), sample(other)] + [sample(0)] * 22
            actual, text = self.probe("--mic")
            self.assertEqual(actual, code)
            self.assertIn(f"音割れの兆候 {other + 1}/24", text)
            self.assertIn("最大 10/160", text)
            if code:
                self.assertIn("離れて", text)

    def test_mic_rejects_impossible_saturation(self):
        for clips in (b"-1", b"161", b"broken"):
            self.stream.read_until.return_value = mic_report().replace(b"\r", b" sat=" + clips + b"\r")
            self.assertEqual(self.probe("--mic")[0], 1)

    @patch("usb_probe.time")
    def test_touch_waits_for_stable_release_press_release(self, clock):
        clock.monotonic.return_value = 0
        states = [1, 0, 0, 1, 0, 1, 1, 0, 0]
        self.stream.read_until.side_effect = [
            f"SANTAMON4 touch={state},{20 + 30 * state}/20\n".encode() for state in states]
        code, text = self.probe("--touch")
        self.assertEqual(code, 0)
        self.assertIn("計測 50", text)
        self.assertIn("復帰", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * len(states))
        self.stream.close.assert_called_once()

    @patch("usb_probe.time")
    def test_touch_stuck_or_invalid(self, clock):
        clock.monotonic.side_effect = [0, .1, .2, .3, 5.4]
        self.stream.read_until.return_value = b"SANTAMON4 touch=0,22/20\n"
        code, text = self.probe("--touch")
        self.assertEqual(code, 1)
        self.assertIn("2/3 で時間切れ", text)
        self.assertIn("基準 20", text)
        clock.monotonic.side_effect = None
        clock.monotonic.return_value = 0
        for report in (b"id=51", b"touch=2,0/0", b"touch=0,2", b"touch=0,2/-1"):
            self.stream.read_until.return_value = b"SANTAMON4 " + report + b"\n"
            self.assertEqual(self.probe("--touch")[0], 1)

    @patch("usb_probe.time")
    def test_light_rehearsal_uses_dwell_and_relative_thresholds(self, clock):
        levels = [54, 200, 50, 51, 50, 50, 50, 129, 130]
        clock.monotonic.side_effect = [0, .1, .2, .3, .5, .6, .7, 1, 1.1, 1.2]
        self.stream.read_until.side_effect = [f"SANTAMON4 light={x}\n".encode() for x in levels]
        code, text = self.probe("--light")
        self.assertEqual(code, 0)
        self.assertIn("50 以下", text)
        self.assertIn("130 以上", text)
        self.assertIn("復帰", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * len(levels))

    @patch("usb_probe.time")
    def test_light_stalled_samples_timeout_and_bad_readings(self, clock):
        clock.monotonic.side_effect = [0, .1, .2, 1, 20]
        self.stream.read_until.side_effect = [f"SANTAMON4 light={x}\n".encode() for x in [240, 0, 0, 30]]
        code, text = self.probe("--light")
        self.assertEqual(code, 1)
        self.assertIn("時間切れ", text)
        self.assertIn("30/255", text)
        self.assertEqual(text.count("55以上"), 2)
        clock.monotonic.side_effect = None
        clock.monotonic.return_value = 0
        self.stream.read_until.side_effect = None
        for report in (b"light=-1", b"light=256", b"light=abc", b"id=51"):
            self.stream.read_until.return_value = b"SANTAMON4 " + report + b"\n"
            self.assertEqual(self.probe("--light")[0], 1)

    @patch("usb_probe.time")
    def test_latency_counts_each_attempt_and_times_only_valid_replies(self, clock):
        good = b"SANTAMON4 tune=1\n"
        self.stream.read_until.side_effect = [good] * 8 + [b"", b"SANTAMON4 id=0 id=51\n"]
        clock.monotonic.side_effect = [n for i in range(8) for n in (i, i + (i+1)/1000)] + [8, 9]
        code, text = self.probe("--latency")
        self.assertEqual(code, 1)
        self.assertIn("8/10", text)
        self.assertIn("不正な応答 2 回", text)
        self.assertIn("中央値 4.5", text)
        self.assertIn("最大 8.0", text)
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 10)
        self.stream.close.assert_called_once()

    @patch("usb_probe.time.sleep")
    def test_latency_all_lost_or_all_successful(self, _):
        self.stream.read_until.return_value = b""
        code, text = self.probe("--latency")
        self.assertEqual(code, 1)
        self.assertIn("0/10", text)
        self.assertNotIn("中央値", text)
        self.stream.read_until.return_value = b"SANTAMON4 tune=1\n"
        self.assertEqual(self.probe("--latency")[0], 0)
