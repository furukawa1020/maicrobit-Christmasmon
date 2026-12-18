"""Live presentation controls with a simulated micro:bit."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class StageTests(unittest.TestCase):
    def setUp(self):
        c = self.chat = Chat()
        self.clock = self.enterContext(patch("santa_chat.time.monotonic", return_value=100))
        c.board = Mock(chatter=True, auto_muted=True, port="test")
        c.ready.set()
        c.can_hear = True
        self.frame = receive(wire())
        c.update(self.frame)

    def do(self, key, value=None):
        self.chat.commands.put((key, value))
        self.chat.controls()

    def process(self, source, result=""):
        from test_live import LiveTests
        c = self.chat
        c.stop.clear()
        c.request(source)
        reply, _, _ = LiveTests.process(self, lambda _: result)
        c.speak(*reply[1:])
        return reply[-1]

    def test_voice_counts_and_clear(self):
        from santa_chat import AddressedAudio
        self.process(b"a")
        self.process(AddressedAudio(b"b"), "会場の声")
        self.process(b"c", "タイマーの残り時間は？")
        self.process("タイマーを止めて")
        self.do("voice_counts")
        report = self.chat.events.queue[-1][1]
        for field in ("受付 3件", "成功 2件", "呼びかけなし 1件", "空の結果 1件"):
            self.assertIn(field, report)
        self.assertNotIn("会場の声", report)
        self.do("clear")
        self.do("voice_counts")
        self.assertEqual(self.chat.events.queue[-1][1].count("0件"), 4)

    def test_review_pauses_automatic_input_and_chatter(self):
        c = self.chat
        self.do("toggle_review")
        self.process(b"first", "歌って")
        self.clock.return_value = 170
        c.phrases.feed = Mock(return_value=None)
        c.update(self.frame)
        c.idle()
        self.assertIn("確認中", c.status)
        c.board.start_auto.assert_not_called()
        c.phrases.feed.assert_not_called()
        self.do("cancel_listen")
        c.update(self.frame)
        c.phrases.feed.assert_called_once()
        for action, arg in (("text", "質問"), ("toggle_review", None), ("clear", None)):
            c.review_pending = True
            self.do(action, arg)
            self.assertFalse(c.review_pending)
        self.assertFalse(c.review_audio)

    def test_escape_discards_voice_before_it_is_submitted(self):
        c = self.chat
        for _ in range(11):
            c.update(receive(wire(900)))
        self.assertTrue(c.phrases.words)
        self.do("cancel_listen")
        self.assertFalse(c.phrases.words)
        self.assertFalse(c.phrases.pre)
        for _ in range(15):
            c.update(receive(wire(900)))
        self.assertFalse(c.phrases.active)
        self.assertTrue(c.jobs.empty())
        self.do("listen")
        self.assertEqual(c.manual_audio, b"")
        self.assertFalse(c.busy)
        self.do("text", "こんにちは")
        self.assertIsNone(c.manual_audio)
        self.assertEqual(c.pending[0], "こんにちは")

    def test_wait_for_answers_after_questions_only(self):
        from chatter import QUIPS
        from play_requests import answer_window
        self.assertIsNone(answer_window("返事を8秒待っていた"))
        c = self.chat
        self.process("サンタもん、返事を八秒待って")
        self.process("返事を31秒待って")
        self.assertEqual(c.answer_wait, 8)
        for question, delay in ((True, 8), (False, 2.5)):
            clip = next(n for n, text in QUIPS.items() if ("？" in text or "言ってね" in text) == question)
            c.auto_at = c.listen_until = 0
            c.update(replace(self.frame, clip=clip, flags=133))
            c.update(replace(self.frame, done=self.frame.done + 1))
            self.assertEqual((c.listen_until, c.auto_at), (100 + delay,) * 2)
        self.process("返事の待ち時間を元に戻して")
        self.assertEqual(c.answer_wait, 4)

    def test_custom_frequency_preserves_rotation_and_enable_switch(self):
        from chatter import SONGS
        c = self.chat
        self.do("auto", False)
        self.process("独り言二回ごとに歌って")
        self.process("独り言11回ごとに歌って")
        self.assertFalse(c.auto)
        self.assertEqual(c.rotation.frequency, 2)
        draw = c.rotation.next_clip
        self.assertNotIn(draw(), SONGS)
        self.assertNotIn(draw("独り言"), SONGS)
        self.assertEqual(draw("歌"), 14)
        self.assertNotIn(draw(), SONGS)
        self.assertEqual(draw(), 5)
        self.assertEqual([draw() in SONGS for _ in range(3)], [False, False, True])
        self.process("歌う頻度を元に戻して")
        self.assertEqual(c.rotation.frequency, 0)
        self.assertIn(c.rotation.until_song, (2, 3))

    def test_pause_timer_keeps_fraction_and_cannot_revive_after_cancel(self):
        c = self.chat
        self.process("10秒のタイマー")
        self.clock.return_value = 102.25
        self.process("タイマーを一時停止して")
        self.clock.return_value = 170
        c.tick_timer()
        self.assertIn(("timer", "一時停止 00:08"), c.events.queue)
        self.process("タイマーを再開")
        self.assertEqual(c.timer_end, 177.75)
        self.process("タイマーを一時停止")
        self.process("タイマーを止めて")
        self.process("タイマーを再開")
        self.assertIsNone(c.timer_end)
        self.process("10秒のタイマー")
        self.process("タイマーを一時停止")
        self.process("8秒のタイマー")
        self.assertIsNone(c.timer_paused)
        self.assertEqual(c.timer_end, 178)

    def test_adjust_running_or_paused_but_not_expired(self):
        from play_requests import countdown_request
        c = self.chat
        self.assertIsNone(countdown_request("タイマーを30秒延長しないで"))
        self.process("タイマーを30秒延長して")
        self.assertIsNone(c.timer_end)
        self.process("1分のタイマー")
        self.clock.return_value = 101.1
        self.process("タイマーを三十秒延長して")
        self.assertEqual(c.timer_end, 190)
        self.process("タイマーを一時停止")
        self.process("タイマーを1分短くして")
        self.assertAlmostEqual(c.timer_paused, 28.9)
        self.process("タイマーを30秒短縮して")
        self.process("タイマーを60分長くして")
        self.assertEqual(c.timer_left, 29)
        self.process("タイマーを再開")
        self.clock.return_value = 160
        self.process("タイマーを10秒延長して")
        self.assertIsNone(c.timer_end)

    def test_game_report_counts_decided_rounds(self):
        from party_games import TiltSelector
        c = self.chat
        for game, outcome in (("A", "win"), ("A", "fail"), ("B", "timeout"), ("C", "cancel")):
            g = c.sensor_game = Mock(title=game, failed="失敗" if outcome == "fail" else "",
                                     deadline=99 if outcome == "timeout" else 120)
            g.sample.return_value = outcome == "win"
            if outcome == "cancel":
                self.do("cancel_listen")
            else:
                c.play_sensor_game(100)
                c.resume()
        c.sensor_game = TiltSelector(0)
        c.play_sensor_game(100)
        self.do("game_record")
        self.assertEqual(c.game_record, {"A": (1, 2), "B": (0, 1)})
        self.assertIn("A　1 / 2回", c.events.queue[-1][1])
        self.do("clear")
        self.assertIn("まだ", c.game_report())

    def test_retry_rechecks_board_and_never_overwrites_a_game(self):
        c = self.chat
        self.do("retry_game")
        self.assertIsNone(c.sensor_game)
        c.speak(None, None, "magnetic_game")
        first = c.sensor_game
        self.assertIsNotNone(first)
        self.do("retry_game")
        self.assertIs(c.sensor_game, first)
        self.do("cancel_listen")
        c.update(replace(self.frame, flags=1))
        self.do("retry_game")
        self.assertIsNone(c.sensor_game)
        c.update(self.frame)
        c.busy = True
        self.do("retry_game")
        self.assertIsNone(c.sensor_game)
        self.assertTrue(c.busy)
        c.busy = False
        self.do("retry_game")
        self.assertIsNot(c.sensor_game, first)
        self.assertIsInstance(c.sensor_game, type(first))
        self.do("clear")
        self.assertIsNone(c.last_game)

    def test_auto_explanation_follows_the_longest_wait(self):
        c = self.chat
        c.typing_until, c.gap_until = 103, 108.1
        self.do("auto_reason")
        self.assertIn("あと約9秒", c.events.queue[-1][1])
        c.idle()
        c.board.start_auto.assert_not_called()
        self.clock.return_value = 109
        self.assertIn("データ", c.auto_blocker(109))
        c.update(self.frame)
        self.assertEqual(c.auto_blocker(109), "")
        c.idle()
        c.board.start_auto.assert_called_once()

    def test_board_states_explain_why_it_is_quiet(self):
        c = self.chat
        for mood, word in ((3, "ロゴ"), (4, "明るい")):
            c.update(replace(self.frame, mood=mood))
            self.assertIn(word, c.auto_blocker(100))
            c.idle()
        c.board.start_auto.assert_not_called()
        c.disconnect()
        self.assertIn("USB", c.auto_blocker(100))
        self.do("auto", False)
        self.assertIn("オフ", c.auto_blocker(100))
