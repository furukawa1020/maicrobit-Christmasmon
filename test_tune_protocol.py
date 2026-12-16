"""Exercise the melody link and chat queues without a board or speech engines."""

import io
import struct
import unittest
from unittest.mock import Mock, patch

from board import Board, FIRST_QUIP, HEADER, MAGIC, NAMES, parse_tune
from chatter import tune_request
from santa_chat import Chat


SILENCE = b"\xff" * 160
NOTES = ((0, 4, 60), (6, 5, 63))


def packet(phase=2, cursor=11, notes=NOTES):
    header = struct.pack("<4sBBBbHHB3x", b"TUN5", phase, cursor, len(notes), -12, 440, 1234, 1)
    return (header + b"".join(map(bytes, notes))).ljust(160, b"\0")


def wire(payload=SILENCE, flags=1, level=0):
    header = HEADER.pack(MAGIC, 5, flags, len(NAMES)-1, 60, 21, 0, 2,
                         0, 0, -990, 10, 40, 30, level, 1, 340, 0)
    return header[:-2] + struct.pack("<H", sum(header) + sum(payload)) + payload


def connect(identity=b"SANTAMON4 tune=1 score=0 id=51"):
    stream = io.BytesIO()
    stream.read_until = lambda end, size: (identity + b"\r\n")[:size]
    stream.reset_input_buffer = lambda: None
    with patch("board.serial.Serial", return_value=stream), patch("board.time.sleep"):
        board = Board("TEST")
    board.heartbeat = lambda: None  # Keep lease renewals separate from command assertions.
    stream.seek(0)
    stream.truncate()
    return board


def receive(board, *args, **kwargs):
    board.buffer.extend(wire(*args, **kwargs))
    return board.read()


class TuneProtocolTests(unittest.TestCase):
    def test_packet_fields_and_bounds(self):
        self.assertEqual(parse_tune(packet()), dict(
            phase=2, frame=11, notes=list(NOTES), shift=-12, hz=440, us=1234, diagnostic=True))
        self.assertEqual(parse_tune(packet(1, 0, ()))["notes"], [])
        notes = [(i, 1, 40) for i in range(35)] + [(249, 1, 84)]
        self.assertEqual(parse_tune(packet(2, 250, notes))["notes"], notes)

    def test_reject_malformed_packets(self):
        for bad in [packet()[:-1], packet() + b"\0", SILENCE, packet(0), packet(4), packet(notes=[]),
                    packet(cursor=251), packet(notes=[(i, 1, 60) for i in range(37)]),
                    packet(notes=[(0, 4, 60), (3, 1, 61)]), packet(notes=[(0, 0, 60)]),
                    packet(notes=[(249, 2, 60)]), packet(notes=[(0, 2, 39)]),
                    packet(notes=[(0, 2, 85)])]:
            with self.subTest(header=bad[:24], size=len(bad)):
                self.assertIsNone(parse_tune(bad))

    def test_capability_and_legacy_audio(self):
        board = connect(b"SANTAMON4 tune=1 score=1 id=51")
        self.assertTrue(receive(board).has_score)
        for identity in [b"SANTAMON4 id=51", b"SANTAMON3 id=51"]:
            frame = receive(connect(identity), packet())
            self.assertFalse(frame.mimic)
            self.assertIsNone(frame.tune)
            self.assertEqual(frame.audio, packet())

    def test_score_state_and_audio_separation(self):
        board = connect()
        for phase, saved in [(1, False), (2, True), (3, False)]:
            frame = receive(board, packet(phase, notes=NOTES if phase == 2 else ()))
            self.assertEqual(frame.audio, SILENCE)
            self.assertEqual(frame.panel("TEST")["tune"]["phase"], phase)
            self.assertTrue(frame.mimic)
            self.assertEqual(frame.has_score, saved)
            regular = receive(board, b"a" * 160)
            self.assertEqual(regular.has_score, saved)
            self.assertIsNone(regular.tune)
            self.assertEqual(regular.audio, b"a" * 160)

    def test_damaged_frame_does_not_create_score(self):
        board = connect()
        bad = wire(packet())
        board.buffer.extend(bad[:-1] + b"!" + wire(packet(9)) + wire())
        # Skip the corrupt wire frame and consume the next complete packet immediately.
        frame = board.read()
        self.assertIsNone(frame.tune)
        self.assertEqual(frame.audio, SILENCE)
        self.assertFalse(board.read().has_score)


class TuneChatTests(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()
        self.chat.board = self.board = connect()
        self.chat.ready.set()
        self.chat.can_hear = True
        self.chat.update(receive(self.board))

    def command(self, key="mimic", enable=True):
        self.chat.commands.put((key, enable))
        self.chat.controls()

    def test_intent_and_reply_routing(self):
        for text in ["ねえ、サンタもん、僕の鼻歌をまねして！", "メロディーを真似してみてください", "まねっこ"]:
            self.assertEqual(tune_request(text), "mimic")
        for text in ["さっきの鼻歌をもう１回", "今のメロディを再生して"]:
            self.assertEqual(tune_request(text), "reprise")
        for text in ["まねしないで", "鼻歌をまねしてる？", "歌って", "もう一回", "静かにして"]:
            self.assertIsNone(tune_request(text))
        self.chat.busy = True
        self.chat.speak(None, None, tune_request("鼻歌をまねして"))
        self.assertFalse(self.chat.busy)
        self.assertEqual(self.board.io.getvalue(), b"RXY")
        self.assertTrue(self.chat.tune_pending)

    def test_busy_and_cancel(self):
        self.chat.busy = True
        self.command()
        self.chat.busy = False
        self.chat.update(receive(self.board, flags=5))
        self.command()
        self.assertEqual(self.board.io.getvalue(), b"")
        self.chat.update(receive(self.board, flags=133))
        self.command()
        self.command()
        self.assertEqual(self.board.io.getvalue(), b"XY")
        self.command(enable=False)
        self.assertFalse(self.chat.tune_pending)
        self.chat.update(receive(self.board, packet(1, 0, ())))
        self.command()
        self.command(enable=False)
        self.assertEqual(self.board.io.getvalue(), b"XYCC")

    def test_mic_off_blocks_recording_but_allows_saved_replay(self):
        self.command("reprise")
        self.chat.update(receive(self.board, packet()))
        self.chat.update(receive(self.board, flags=0))
        self.command()
        self.assertEqual(self.board.io.getvalue(), b"")
        self.command("reprise")
        self.assertEqual(self.board.io.getvalue(), b"XP")

    def test_chatter_with_mic_off_never_opens_mic(self):
        self.chat.board = self.board = connect(b"SANTAMON4 tune=1 score=0 auto_mute=1 id=51")
        self.chat.auto = False  # Started with --no-chatter.
        self.chat.ready.clear()
        self.chat.can_hear = False
        self.chat.update(receive(self.board, flags=0))
        self.chat.idle()
        self.assertEqual(self.board.io.getvalue(), b"")
        self.command("auto", True)
        with patch("santa_chat.time.monotonic", return_value=self.chat.auto_at + 2):
            self.chat.update(receive(self.board, flags=0))
            self.chat.idle()
            self.chat.idle()
        self.assertEqual(self.board.io.getvalue(), b"X" + bytes([128 + FIRST_QUIP]))
        self.command("auto", False)
        self.chat.ready.set()
        self.chat.auto_at = self.chat.resume_at = 0
        self.chat.update(receive(self.board, flags=0))
        self.chat.idle()
        self.assertEqual(self.board.io.getvalue(), b"X" + bytes([128 + FIRST_QUIP]) + b"X")
        self.assertTrue(self.chat.jobs.empty())

    def test_legacy_mic_off_and_missing_recognition(self):
        self.chat.can_hear = False
        self.chat.update(receive(self.board, flags=0))
        self.chat.auto_at = 0
        self.chat.idle()
        self.assertIn("一時停止", self.chat.status)
        self.assertEqual(self.board.io.getvalue(), b"")
        self.chat.update(receive(self.board, flags=1))
        self.chat.auto_at = 0
        self.chat.idle()
        self.assertEqual(self.board.io.getvalue(), bytes([128 + FIRST_QUIP]))

    def test_pending_and_telemetry_never_reach_speech_or_auto(self):
        self.chat.phrases.feed = Mock(return_value=None)
        self.command()
        for payload in [SILENCE, packet(1, 0, ()), packet(), packet(3, 0, ())]:
            self.chat.resume_at = 0
            self.chat.update(receive(self.board, payload, level=950))
            self.chat.resume_at = self.chat.auto_at = 0
            self.chat.idle()
        self.chat.pending.append("こんにちは")
        self.chat.update(receive(self.board, packet(3, 0, ())))
        self.chat.idle()
        self.chat.phrases.feed.assert_not_called()
        self.assertTrue(self.chat.jobs.empty())
        self.assertFalse(self.chat.tune_pending)
        self.assertEqual(self.board.io.getvalue(), b"XY")
        self.chat.update(receive(self.board, level=950))
        self.chat.phrases.feed.assert_not_called()
        self.chat.idle()
        self.assertEqual(self.chat.jobs.get_nowait()[1], "こんにちは")

    def test_timeout_releases_pending_and_allows_retry(self):
        self.command()
        with patch("santa_chat.time.monotonic", return_value=self.chat.tune_pending + .01):
            self.chat.update(receive(self.board))
        self.assertFalse(self.chat.tune_pending)
        self.assertTrue(any(key == "info" for key, _ in self.chat.events.queue))
        self.command()
        self.assertEqual(self.board.io.getvalue(), b"XYXY")

    def test_disconnect_resets_pending_and_legacy_board_ignores_controls(self):
        self.command()
        self.chat.disconnect()
        self.assertTrue(self.board.io.closed)
        self.assertIsNone(self.chat.frame)
        self.assertFalse(self.chat.tune_pending)
        self.command()
        self.chat.board = legacy = connect(b"SANTAMON4 id=51")
        self.chat.update(receive(legacy))
        self.command()
        self.command("reprise")
        self.assertEqual(legacy.io.getvalue(), b"")


if __name__ == "__main__":
    unittest.main()
