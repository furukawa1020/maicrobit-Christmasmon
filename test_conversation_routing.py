"""会話画面で歌やゲームと重なる発話を、音声・機器・モデルなしで試す。"""

from contextlib import nullcontext
import unittest
from unittest.mock import patch

from brain import Brain
from carols import SPARK
from santa_chat import Chat


class ConversationRoutingTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        mock = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def converse(self, *words):
        chat = Chat()
        chat.speaker = "captions"
        results = []
        for word in words:
            chat.jobs.put((chat.turn, word, "", None))

        def finish(item):
            results.append(item[3])
            if len(results) == len(words):
                chat.stop.set()

        with (patch("santa_chat.Brain", return_value=self.bot), patch("santa_chat.Thread"),
              patch("santa_chat.engine", return_value=nullcontext("test")),
              patch("hearing.SpeechDetector"), patch("hearing.Hearing") as hearing,
              patch("santa_chat.Path.read_bytes", return_value=b"wav"),
              patch("santa_chat.convert_voice", return_value=b"pcm"),
              patch.object(chat, "emit") as emit, patch.object(chat.answers, "put", side_effect=finish)):
            hearing.return_value.transcribe.return_value = ""
            chat.think()
        messages = [call.args[1] for call in emit.call_args_list if call.args[0] == "santa"]
        return messages, results

    def test_rewound_story_accepts_song_choice_before_repertoire(self):
        lines, songs = self.converse("クリスマスの物語", "森", "鈴", "物語を一つ戻して", "歌",
                                     "お話を一つ戻して", "サンタもん、うた！", "歌")
        self.assertIn("帽子", lines[2])
        self.assertEqual(lines[1], lines[3])
        self.assertIn("ハモった", lines[4])
        self.assertEqual(lines[4], lines[6])
        self.assertEqual(songs, [None] * 7 + [SPARK])
        self.request.assert_not_called()

    def test_forest_allows_explicit_song_requests_and_other_scenes_allow_short_calls(self):
        lines, songs = self.converse("クリスマスの物語", "森", "歌って", "歌", "物語を一つ戻して",
                                     "物語を一つ戻して", "屋根", "うた")
        self.assertEqual(songs[2], SPARK)
        self.assertIn("ハモった", lines[3])
        self.assertIsNotNone(songs[-1])
        self.request.assert_not_called()

    def test_meter_prompt_expires_even_for_controls_that_do_not_add_a_turn(self):
        question = "BPM90で8小節は何秒？"
        lines, _ = self.converse(question, b"silence", "もう一度言って", "4拍子")
        self.assertEqual(lines[0], lines[1])
        self.assertIn("約21.333秒", lines[-1])
        self.request.assert_not_called()
        for command in ("ジングルベルの歌詞を見せて", "明るさゲーム", "ゆっくり話して", "歌って"):
            with self.subTest(command=command):
                lines, _ = self.converse(question, command, "4拍子")
                self.assertIn("何拍子", lines[0])
                self.assertEqual(lines[-1], "雑談なのだ。")
