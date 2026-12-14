"""会話の操作と遊びを接続機器なしで再現する。"""

import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from carols import Repertoire
from play_requests import Activities, TimedPause, janken_reply, light_request, pause_seconds
from santa_chat import Chat
from test_chat import receive, wire


class QuizTests(unittest.TestCase):
    def setUp(self):
        self.games = Activities()
        self.choose = patch("play_requests.random.choice", side_effect=lambda questions: questions[0])
        self.choose.start()
        self.addCleanup(self.choose.stop)

    def test_choices_only_apply_to_one_pending_question(self):
        say = self.games.reply
        self.assertIsNone(say("２番"))
        self.assertIn("2番、トナカイ", say("クリスマスクイズを出して！"))
        self.assertIsNone(say("明るさは？"))
        self.assertIn("どれか", say("4番"))
        self.assertIn("正解", say("答えは二番です"))
        self.assertIsNone(say("二番"))
        say("三択クイズ")
        self.assertIn("正解", say("トナカイだと思う"))
        say("3択クイズ")
        self.assertIn("おしい！答えは2番", say("1番"))

    def test_quiz_and_number_game_never_consume_the_same_answer(self):
        say = self.games.reply
        say("数当てゲーム")
        say("クリスマスクイズ")
        self.assertIn("トナカイ", say("ギブアップ"))
        self.assertIsNone(say("5"))
        say("三択クイズ")
        with patch("play_requests.random.randint", return_value=13):
            say("数当てゲーム")
        self.assertIn("13", say("ギブアップ"))
        self.assertIsNone(say("1"))


class NumberGameTests(unittest.TestCase):
    def test_one_answer_across_questions_and_valid_guesses_only(self):
        games = Activities()
        with patch("play_requests.random.randint", return_value=13) as choose:
            self.assertIsNone(games.reply("十"))
            self.assertIn("1から20", games.reply("サンタもん、数当てゲーム！"))
            self.assertIn("大きい", games.reply("１０"))
            self.assertIsNone(games.reply("気温は何度？"))
            self.assertIn("小さい", games.reply("二十かな？"))
            self.assertIn("1から20", games.reply("21"))
            self.assertIn("3回", games.reply("答えは十三です"))
            self.assertIsNone(games.reply("13"))
            choose.assert_called_once_with(1, 20)

    def test_surrender_ends_round_and_discloses_the_number(self):
        games = Activities()
        with patch("play_requests.random.randint", return_value=7):
            games.reply("数あてゲームを始めて")
        self.assertIn("7", games.reply("ギブアップ"))
        self.assertIsNone(games.reply("7"))


class JankenTests(unittest.TestCase):
    def test_score_counts_each_draw_once_from_the_players_side(self):
        games = Activities()
        self.assertIn("まだ", games.reply("じゃんけんの成績は？"))
        with patch("play_requests.random.randrange", return_value=0) as choose:
            for hand in ("グー", "パー", "パー", "チョキ"):
                games.reply("じゃんけん、" + hand)
            for _ in range(2):
                self.assertEqual(games.reply("ジャンケンの勝敗を教えて"), "きみは2勝1敗、あいこは1回なのだ！")
            self.assertEqual(choose.call_count, 4)
        self.assertIsNone(games.reply("今日は何曜日？"))
        self.assertIn("まだ", Activities().reply("じゃんけんの結果"))

    def test_all_hands_from_the_players_perspective(self):
        wins = {"グー": "チョキ", "チョキ": "パー", "パー": "グー"}
        for index, santa in enumerate(wins):
            for player in wins:
                with patch("play_requests.random.randrange", return_value=index):
                    reply = janken_reply(f"サンタもん、じゃんけん、{player}！")
                self.assertIn("ぼくは" + santa, reply)
                expected = ("あいこ" if player == santa else
                            "きみの勝ち" if wins[player] == santa else "ぼくの勝ち")
                self.assertIn(expected, reply)

    def test_only_an_explicit_hand_starts_a_round(self):
        for text in ("ジャンケンポン、ちょき", "最初はグー、じゃんけん、ぱー", "じゃんけん僕はぐう"):
            self.assertIsNotNone(janken_reply(text), text)
        for text in ("グー", "じゃんけんは好き？", "じゃんけん、パーは出さない", "じゃんけんのルール"):
            self.assertIsNone(janken_reply(text), text)

    def test_whisper_hand_variants_require_a_game_cue(self):
        with patch("play_requests.random.randrange", return_value=0):
            self.assertIn("あいこ", janken_reply("じゃんけん!くー!"))
            self.assertIn("ぼくの勝ち", janken_reply("サンタモン ジャンケン 初期"))
        for text in ("初期", "くー！", "じゃんけんの初期設定", "初期設定を教えて"):
            self.assertIsNone(janken_reply(text))

    def test_voice_and_type_use_same_reply_without_ollama(self):
        text = "じゃんけん、チョキ"
        for source in (text, b"mic"):
            c = Chat()
            c.request(source)
            with (patch("santa_chat.Brain") as brain, patch("santa_chat.Thread"),
                  patch("santa_chat.engine", return_value=nullcontext("test")),
                  patch("hearing.SpeechDetector"), patch("hearing.Hearing") as hearing,
                  patch("play_requests.random.randrange", return_value=0),
                  patch("santa_chat.synthesize", return_value=b"wav") as synth,
                  patch("santa_chat.convert_voice", return_value=b"pcm"),
                  patch.object(c.answers, "put", side_effect=lambda item: c.stop.set())):
                hearing.return_value.transcribe.return_value = text
                c.think()
                reply = "ぼくはグー！ぼくの勝ちなのだ！"
                brain.return_value.reply.assert_not_called()
                brain.return_value.remember.assert_called_once_with(text, reply)
                synth.assert_called_once_with("test", 3, reply, 1.09)


class TimedPauseTests(unittest.TestCase):
    def setUp(self):
        clock = patch("santa_chat.time.monotonic", return_value=100)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        self.chat = Chat()
        self.chat.board = Mock(port="TEST", chatter=True)
        self.chat.update(receive(wire()))

    def do(self, key, value):
        self.chat.commands.put((key, value))
        self.chat.controls()

    def test_seconds_and_minutes(self):
        for text, value in [("サンタもん、３０秒静かにして！", 30), ("1分間だけ静かにして", 60),
                            ("三十秒しずかにして", 30), ("五分黙って", 300), ("0秒黙って", 0),
                            ("6分静かにして", 0), ("静かにして", None), ("1分黙ってないで", None),
                            ("1分静かにしてって言った？", None)]:
            self.assertEqual(pause_seconds(text), value, text)

    def test_punctuation_and_polite_requests_do_not_turn_pause_into_off(self):
        for ending in ("静かにして？", "静かにしてくれる？", "静かにして下さい", "だまって"):
            self.assertEqual(pause_seconds("30秒" + ending), 30)
        self.assertEqual(pause_seconds("1時間静かにして"), 0)
        self.assertEqual(pause_seconds("5分で何秒になる？"), None)

    def test_combined_minutes_and_seconds_are_limited_as_a_whole(self):
        for value, expected in [("1分30秒", 90), ("２分０５秒", 125), ("一分十秒", 70),
                                ("4分五十九秒", 299), ("5分0秒", 300), ("5分1秒", 0),
                                ("1分60秒", 0), ("一分一二秒", 0), ("1秒2秒", 0)]:
            self.assertEqual(pause_seconds(value + "だけ静かにして"), expected, value)

    def test_countdown_and_restart(self):
        self.chat.speak(None, None, TimedPause(30))
        self.now.return_value = 129.1
        self.chat.idle()
        self.assertIn("あと1秒", self.chat.status)
        self.assertFalse(self.chat.auto)
        self.now.return_value = 130
        self.chat.update(receive(wire()))
        self.chat.idle()
        self.assertTrue(self.chat.auto)
        self.chat.board.start_auto.assert_called_once()

    def test_pause_is_applied_before_advancing_to_next_question(self):
        c = self.chat
        c.ready.set()
        c.pending.append("何度？")
        c.speak(None, None, TimedPause(30))
        c.idle()
        self.assertEqual(c.jobs.get_nowait()[1], "何度？")
        self.assertFalse(c.auto)
        self.assertEqual(c.pause_until, 130)

    def test_typing_just_before_expiry_defers_the_next_clip(self):
        self.chat.speak(None, None, TimedPause(30))
        self.do("typing", 129.8)
        for now in (130, 133):
            self.now.return_value = now
            self.chat.update(receive(wire()))
            self.chat.idle()
            self.assertTrue(self.chat.auto)
            self.assertEqual(self.chat.board.start_auto.call_count, int(now == 133))

    def test_manual_mode_takes_precedence(self):
        self.chat.pause_for(0)
        self.assertTrue(self.chat.auto)
        self.chat.pause_for(30)
        self.do("auto", True)
        self.assertTrue(self.chat.auto)
        self.assertFalse(self.chat.pause_until)
        self.chat.pause_for(30)
        self.do("auto", False)
        self.chat.pause_for(20)
        self.now.return_value += 60
        self.chat.idle()
        self.assertFalse(self.chat.auto)
        self.assertFalse(self.chat.pause_until)


class LightGameTests(unittest.TestCase):
    def setUp(self):
        clock = patch("santa_chat.time.monotonic", return_value=100)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        c = self.chat = Chat()
        c.board = Mock(port="TEST", chatter=True)
        c.ready.set()
        self.frame = receive(wire())
        self.frame.flags &= ~1  # also playable by text with the mic off
        c.update(self.frame)
        c.speak(None, None, "light_game")

    def sample(self, after, level):
        self.now.return_value = 100 + after
        self.frame.light = level
        self.chat.update(self.frame)
        self.chat.idle()

    def test_command_and_one_song_after_a_sustained_shadow(self):
        self.assertTrue(light_request("サンタもん、明るさゲーム！"))
        self.assertTrue(light_request("光ゲームを始めて"))
        self.assertFalse(light_request("明るさゲームはしないで"))
        self.assertFalse(light_request("明るさゲームって何？"))
        c = self.chat
        for sample in [(0, 10), (.25, 200), (.5, 40), (.75, 25), (1, 10)]:
            self.sample(*sample)
        self.assertTrue(c.sensor_game.covered)
        self.sample(1.25, 100)
        self.assertTrue(c.jobs.empty())
        self.sample(1.5, 155)
        self.sample(1.75, 210)
        self.assertIsNone(c.sensor_game)
        self.assertIsNotNone(Repertoire().choose(c.jobs.get_nowait()[1]))
        self.assertTrue(c.jobs.empty())
        c.board.start_auto.assert_not_called()

    def test_repeated_frames_short_dips_and_lost_samples_do_not_win(self):
        self.sample(0, 150)
        for _ in range(60):
            self.sample(.1, 0)
        self.sample(.25, 150)
        self.sample(.4, 5)
        self.sample(1.5, 0)
        self.sample(1.8, 150)
        self.assertFalse(self.chat.sensor_game.covered)
        self.assertTrue(self.chat.jobs.empty())
        self.sample(20, 150)
        self.assertIsNone(self.chat.sensor_game)
        self.assertTrue(self.chat.jobs.empty())

    def test_escape_disconnect_or_another_request_ends_the_game(self):
        c = self.chat
        c.commands.put(("cancel_listen", None))
        c.controls()
        self.assertIsNone(c.sensor_game)
        c.speak(None, None, "light_game")
        c.commands.put(("text", "何度？"))
        c.controls()
        c.idle()
        self.assertIsNone(c.sensor_game)
        self.assertEqual(c.jobs.get_nowait()[1], "何度？")
        c.speak(None, None, "light_game")
        self.assertIsNotNone(c.sensor_game)
        c.disconnect()
        self.assertIsNone(c.sensor_game)
        c.speak(None, None, "light_game")
        self.assertIsNone(c.sensor_game)
        self.assertTrue(c.jobs.empty())
