"""USB handshake, old clip tables and PCM transfers with a simulated port."""

import io
import unittest
from unittest.mock import Mock, call, patch

import numpy as np
from scipy.io import wavfile

from board import Board, FIRST_QUIP, HEADER, MAGIC, NAMES, convert_voice, selected_port


def port(*lines):
    stream = Mock()
    reports = iter(lines or (b"SANTAMON4 id=51\r\n",))
    stream.write.side_effect = len
    stream.read_until.side_effect = lambda end, size: (
        next(reports)[:size] if end == b"\n" else b"\nVOICE\n")
    stream.read.return_value = b">"
    return stream


def connect(stream):
    with patch("board.serial.Serial", return_value=stream), patch("board.time.sleep"):
        return Board("TEST")


def packet(clip, playing=False):
    header = HEADER.pack(MAGIC, 1, 4 if playing else 0, clip, 1, 21, 0, 0,
                         0, 0, 0, 0, 0, 0, 10, 0, 250, 0)
    audio = b"\xff" * 160
    return header[:-2] + (sum(header) + sum(audio)).to_bytes(2, "little") + audio


class ConnectionTests(unittest.TestCase):
    @patch.dict("os.environ", SANTA_SERIAL=" 9904abc ", SANTA_PORT="")
    @patch("board.microbit_devices")
    def test_stable_serial_tracks_the_same_board_across_port_changes(self, devices):
        devices.return_value = [("COM3", "9904ABC")]
        self.assertEqual(selected_port(), "COM3")
        devices.return_value = [("COM3", "9904ABA"), ("COM9", "9904ABC")]
        self.assertEqual(selected_port(), "COM9")

    @patch.dict("os.environ", SANTA_SERIAL="9904ABC", SANTA_PORT="COM3")
    @patch("board.microbit_devices")
    @patch("board.serial.Serial")
    def test_missing_ambiguous_or_conflicting_serial_never_opens_port(self, serial, devices):
        for found in [[("COM3", "9904ABC1")], [("COM9", "9904ABC")],
                      [("COM3", "9904ABC"), ("COM9", "9904ABC")]]:
            with self.subTest(found=found):
                devices.return_value = found
                with self.assertRaisesRegex(OSError, "SANTA_SERIAL"):
                    Board()
        serial.assert_not_called()

    @patch.dict("os.environ", SANTA_PORT=" com7 ", SANTA_SERIAL="")
    @patch("board.microbit_ports", return_value=["COM3", "COM7"])
    def test_choose_one_detected_v2_port(self, _):
        with patch("board.serial.Serial", return_value=port()) as serial, patch("board.time.sleep"):
            self.assertEqual(Board().port, "COM7")
        self.assertEqual(serial.call_args.args[0], "COM7")

    @patch.dict("os.environ", SANTA_SERIAL="")
    @patch("board.serial.Serial")
    def test_no_fallback_to_a_different_board(self, serial):
        for requested, found in [("COM7", ["COM3"]), ("", ["COM3", "COM7"])]:
            with self.subTest(requested=requested), patch.dict("os.environ", SANTA_PORT=requested), \
                    patch("board.microbit_ports", return_value=found):
                with self.assertRaisesRegex(OSError, "SANTA_PORT.*COM3"):
                    Board()
        serial.assert_not_called()

    def test_retry_incomplete_or_stale_identity(self):
        for first in (b"", b"SANTAMON4 tune=1", b"\r\n", b"noise\n"):
            with self.subTest(first=first):
                stream = port(first, b"SANTAMON3 id=51\r\n")
                board = connect(stream)
                self.assertTrue(board.songs)
                self.assertFalse(board.chatter)
                self.assertEqual(stream.write.call_args_list,
                                 [call(b"-"), call(b"?"), call(b"?"), call(b"+")])
                self.assertEqual(stream.timeout, .035)

    def test_bound_identity_reads_to_firmware_buffer(self):
        report = b"SANTAMON4 tune=1 extra=".ljust(255, b"x") + b"\n"
        self.assertTrue(connect(port(report)).mimic)
        overlong = report[:-1] + b"x" * 8192 + b"\n"
        stream = port(overlong, overlong)
        with self.assertRaisesRegex(OSError, "機種情報"):
            connect(stream)
        self.assertEqual(stream.read_until.call_args_list, [call(b"\n", size=256)] * 2)
        stream.close.assert_called_once_with()

    def test_conflicting_or_invalid_fields_need_a_clean_report(self):
        for invalid in (b"tune=1 tune=0", b"tune=1 id=", b"tune=1 id=\xff",
                        b"tune=1 \0", b"tune=1 score==1"):
            with self.subTest(invalid=invalid):
                stream = port(b"SANTAMON4 " + invalid + b"\n", b"SANTAMON3 id=51\n")
                self.assertFalse(connect(stream).mimic)
                self.assertEqual(stream.read_until.call_count, 2)

    def test_unknown_or_truncated_identity_releases_port_after_one_retry(self):
        for line in (b"SANTAMON40 id=1\n", b"SANTAMON4 id=51", b""):
            with self.subTest(line=line):
                stream = port(line, line)
                with self.assertRaisesRegex(OSError, "機種情報"):
                    connect(stream)
                stream.close.assert_called_once()
                self.assertEqual(stream.write.call_args_list, [call(b"-"), call(b"?"), call(b"?")])

    def test_flags_including_last_field(self):
        for flags in (b"tune=1 auto_mute=1 score=1", b"score=1\tauto_mute=1  tune=1",
                      b"score=1 tune=1 auto_mute=1"):
            with self.subTest(flags=flags):
                board = connect(port(b"SANTAMON4 " + flags + b"\r\n"))
                self.assertTrue(board.mimic and board.has_score and board.auto_muted)
        for line in (b"SANTAMON4 tune=10 score=1 auto_mute=10\n",
                     b"SANTAMON3 tune=1 score=1 auto_mute=1\n"):
            board = connect(port(line))
            self.assertFalse(board.mimic or board.has_score or board.auto_muted)

    @patch("board.time.monotonic", return_value=10)
    def test_expired_link_uses_only_new_frames(self, clock):
        stream = port()
        board = connect(stream)
        stream.reset_mock()
        board.buffer.extend(packet(1) + b"ZD")
        stream.in_waiting = 0
        stream.read.return_value = packet(2)
        clock.return_value = 13.01
        self.assertEqual(board.read().clip, 2)
        self.assertEqual(stream.method_calls[:2], [call.reset_input_buffer(), call.write(b"+")])
        self.assertEqual(board.buffer, b"")

    @patch("board.time.monotonic", return_value=10)
    def test_normal_renewal_preserves_buffered_frame(self, clock):
        stream = port()
        board = connect(stream)
        stream.reset_mock()
        board.buffer.extend(packet(1))
        clock.return_value = 13
        self.assertEqual(board.read().clip, 1)
        stream.write.assert_called_once_with(b"+")
        stream.reset_input_buffer.assert_not_called()
        stream.read.assert_not_called()

    def test_replay_only_uses_saved_score(self):
        stream = port(b"SANTAMON4 tune=1 score=1\n")
        board = connect(stream)
        stream.reset_mock()
        board.replay_score()
        stream.write.assert_called_once_with(b"P")
        board.has_score = False
        with self.assertRaises(ValueError):
            board.replay_score()
        stream.write.assert_called_once()

    def test_first_heartbeat_failure_releases_port(self):
        for failure in (0, OSError("USB")):
            with self.subTest(failure=failure), patch("board.time.monotonic", return_value=0):
                stream = port()
                stream.write.side_effect = [1, 1, failure]
                with self.assertRaisesRegex(OSError, "通信の開始"):
                    connect(stream)
                stream.close.assert_called_once()
                self.assertEqual(stream.write.call_args, call(b"+"))


class LegacyFrameTests(unittest.TestCase):
    def test_next_good_frame_returned_without_another_read(self):
        stream = port()
        board = connect(stream)
        bad = bytearray(packet(4))
        bad[-1] = 0
        board.buffer.extend(b"noise" + bad + packet(230) + packet(2) + packet(3))
        self.assertEqual(board.read().clip, 2)
        self.assertEqual(board.damaged_frames, 2)
        self.assertEqual(board.read().clip, 3)
        self.assertEqual(board.damaged_frames, 2)
        stream.read.assert_not_called()

    def test_partial_sync_after_corruption_is_preserved(self):
        for cut in (1, 2, 3, 4, 31, 191):
            with self.subTest(cut=cut):
                stream = port()
                board = connect(stream)
                frame = packet(3)
                board.buffer.extend(packet(233) + frame[:cut])
                self.assertIsNone(board.read())
                stream.read.assert_not_called()
                stream.in_waiting = len(frame) - cut
                stream.read.return_value = frame[cut:]
                self.assertEqual(board.read().clip, 3)
                stream.read.assert_called_once()

    def test_clip_translation_and_recovery(self):
        for model, live in ((b"ZUNDA2", FIRST_QUIP - 1), (b"SANTAMON3", FIRST_QUIP)):
            with self.subTest(model=model):
                board = connect(port(model + b" id=51\r\n"))
                board.buffer.extend(packet(live - 1, True) + packet(live, True)
                                    + packet(live + 2, True) + packet(live + 1))
                self.assertEqual(board.read().clip, live - 1)
                self.assertEqual(board.read().panel("TEST")["clip"], "おしゃべり")
                self.assertIsNone(board.read())
                self.assertEqual(board.read().panel("TEST")["clip"], "")
                self.assertEqual(board.buffer, b"")

    def test_current_clip_table_unchanged(self):
        board = connect(port())
        board.buffer.extend(packet(FIRST_QUIP, True) + packet(len(NAMES) - 1))
        self.assertEqual(board.read().panel("TEST")["clip"], "ひとりごと")
        self.assertEqual(board.read().panel("TEST")["clip"], "")


class ConvertVoiceTests(unittest.TestCase):
    def wav(self, dtype, frames=512):
        data = io.BytesIO()
        wavfile.write(data, 24000, np.zeros(frames, dtype=dtype))
        return data.getvalue()

    def test_reject_invalid_sample_formats(self):
        for dtype in (np.uint8, np.int32, np.float32):
            with self.subTest(dtype=dtype), self.assertRaisesRegex(ValueError, "16ビット"):
                convert_voice(self.wav(dtype))

    def test_reject_empty_pcm(self):
        with self.assertRaisesRegex(ValueError, "音声データがありません"):
            convert_voice(self.wav(np.int16, frames=0))

    def test_valid_pcm_is_padded_to_block_boundary(self):
        pcm = convert_voice(self.wav(np.int16))
        self.assertEqual(len(pcm), 1024)
        self.assertEqual(pcm[:128], bytes(range(128)))
        self.assertEqual(pcm[128], 128)

    def test_limit_includes_ramps_and_resampler_rounding(self):
        last_frame = (96 * 1024 - 256) * 384 // 125
        self.assertEqual(len(convert_voice(self.wav(np.int16, last_frame))), 96 * 1024)
        with patch("scipy.signal.resample_poly") as resample:
            self.assertEqual(convert_voice(self.wav(np.int16, last_frame + 1)), b"")
            resample.assert_not_called()

    def test_excess_digital_silence_can_fit_a_reply_on_the_board(self):
        limit = (96 * 1024 - 256) * 384 // 125
        samples = np.zeros(limit + 4000, dtype=np.int16)
        samples[3200:3300] = 16000
        samples[-4500:-4400] = -16000
        raw = io.BytesIO()
        wavfile.write(raw, 24000, samples)
        expected = io.BytesIO()
        wavfile.write(expected, 24000, samples[2000:-2000])
        pcm = convert_voice(raw.getvalue())
        self.assertEqual(len(pcm), 96 * 1024)
        self.assertEqual(pcm, convert_voice(expected.getvalue()))

    def test_quiet_edges_and_internal_pauses_are_never_trimmed(self):
        samples = np.zeros(310000, dtype=np.int16)
        samples[0] = samples[-1] = 1
        raw = io.BytesIO()
        wavfile.write(raw, 24000, samples)
        self.assertEqual(convert_voice(raw.getvalue()), b"")

    def test_waveform_edges_meet_ramps_without_a_jump(self):
        for length in (1, 64, 2400):
            with self.subTest(length=length):
                data = io.BytesIO()
                samples = 30000 * np.cos(2 * np.pi * 500 * np.arange(length) / 24000)
                wavfile.write(data, 24000, samples.astype(np.int16))
                pcm = convert_voice(data.getvalue())
                end = 128 + (length * 125 + 383) // 384
                self.assertEqual(pcm[127:129], bytes([127, 128]))
                self.assertEqual(pcm[end-1:end+1], bytes([128, 127]))
                if length == 2400:
                    self.assertGreater(max(pcm[160:end-32]), 170)
                    self.assertLess(min(pcm[160:end-32]), 86)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.stream = port()
        self.board = connect(self.stream)
        self.stream.reset_mock()
        self.stream.timeout = .075
        self.audio = b"a" * 1024 + b"b" * 1024

    def test_complete_transfer(self):
        self.board.send_voice(self.audio)
        self.assertEqual(self.stream.write.call_args_list,
                         [call(b"V"), call(b"ZV\x02\xfd"), call(b"a" * 1024), call(b"b" * 1024)])
        self.assertEqual(self.stream.read.call_count, 3)
        self.assertEqual(self.stream.timeout, .075)

    def test_stopped_transfer_preserves_pending_input(self):
        self.stream.reset_mock()
        self.board.buffer.extend(b"pending")
        with self.assertRaises(InterruptedError):
            self.board.send_voice(self.audio, lambda: True)
        self.assertEqual(self.board.buffer, b"pending")
        self.stream.reset_input_buffer.assert_not_called()
        self.stream.write.assert_not_called()
        self.stream.read_until.assert_not_called()
        self.assertEqual(self.stream.timeout, .075)

    def test_stop_during_handshake_skips_header(self):
        with self.assertRaises(InterruptedError):
            self.board.send_voice(self.audio, Mock(side_effect=[False, True]))
        self.stream.write.assert_called_once_with(b"V")
        self.stream.read_until.assert_called_once()
        self.stream.read.assert_not_called()
        self.assertEqual(self.stream.timeout, .075)

    def test_short_write_stops_before_ack(self):
        for counts, stage in (([0], "要求"), ([1, 3], "ヘッダー"),
                              ([1, 4, 512], "ブロック 1"), ([1, 4, 1024, 0], "ブロック 2")):
            with self.subTest(stage=stage):
                self.stream.reset_mock()
                self.stream.write.side_effect = counts
                with self.assertRaisesRegex(OSError, stage):
                    self.board.send_voice(self.audio)
                self.assertEqual(self.stream.write.call_count, len(counts))
                self.assertEqual(self.stream.read.call_count, max(0, len(counts) - 2))
                self.assertEqual(self.stream.timeout, .075)

    def test_ack_error_reports_stage_and_stops_transfer(self):
        for offset, stage in enumerate(("ヘッダー", "ブロック 1", "ブロック 2")):
            for reply, reason in ((b"", "タイムアウト"), (b"!", "本体が中断"),
                                  (b"\x04", "予期しない応答.*0x04"),
                                  (OSError("USB"), "読み取れません")):
                with self.subTest(stage=stage, reply=reply):
                    self.stream.reset_mock()
                    self.stream.read.side_effect = [b">"] * offset + [reply]
                    with self.assertRaisesRegex(OSError, f"{stage}.*{reason}"):
                        self.board.send_voice(self.audio)
                    self.assertEqual(self.stream.write.call_count, offset + 2)
                    self.assertEqual(self.stream.read.call_count, offset + 1)
                    self.assertEqual(self.stream.timeout, .075)

    def test_unplug_during_pcm_write(self):
        self.stream.write.side_effect = [1, 4, OSError("USB")]
        with self.assertRaisesRegex(OSError, "ブロック 1"):
            self.board.send_voice(self.audio)
        self.assertEqual(self.stream.timeout, .075)


if __name__ == "__main__":
    unittest.main()
