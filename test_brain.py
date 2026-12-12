"""会話部分を単体で検証。マイク、本体、Ollama がない環境でも実行可能。"""

import json
import unittest
from unittest.mock import patch

from brain import Brain


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain(timeout=4)
        patcher = patch("brain.HTTPConnection")
        self.addCleanup(patcher.stop)
        self.http = patcher.start()
        self.connection = self.http.return_value
        self.result = self.connection.getresponse.return_value
        self.result.status = 200
        self.result.read.return_value = json.dumps({
            "message": {"content": "サンタもん：鈴の音が大好きなのだ！🎄"}
        }).encode()

    def test_instant(self):
        for phrase in ["ずんだサンタ、こんにちは。", "ありがとう！", "お名前は何ですか", "さみしいよ", ""]:
            self.assertTrue(self.bot.reply(phrase))
        self.assertRegex(self.bot.reply("今は何時？"), r"\d+時(?:\d+分|ちょうど)")
        self.http.assert_not_called()

    def test_fairy_identity(self):
        for phrase in ("自己紹介して！", "サンタモンってだれ？", "きみの名前は何？", "あなたは誰ですか？"):
            with self.subTest(phrase=phrase):
                response = self.bot.reply(phrase)
                self.assertIn("クリスマスの妖精", response)
                self.assertIn("サンタもん", response)
                self.assertIn("スパークガレージ", response)
        for phrase in ("さんたもん、どこにすんでるの？", "おうちはどこ？"):
            self.assertIn("スパークガレージに住んでいる", self.bot.reply(phrase))
        self.assertIn("スパークガレージから", self.bot.reply("はじめまして、君はどこからやってきたの？"))
        self.assertIn("クリスマスの時だけ", self.bot.reply("いつ会えるの？"))
        for phrase in ("ずんだもんって誰？", "ズンダモン", "あなたはずんだモンでしょ？"):
            with self.subTest(phrase=phrase):
                response = self.bot.reply(phrase)
                self.assertIn("ずんだもんって誰なのだ？", response)
                self.assertIn("スパークガレージにクリスマスだけ現れる", response)
                self.assertIn("サンタもんなのだ", response)
        self.assertIn("スパークガレージの星", self.bot.reply("どんな歌が歌えるの？"))
        self.http.assert_not_called()

    def test_persona_is_sent_and_kept(self):
        self.result.read.return_value = json.dumps({
            "message": {"content": "ぼくはずんだもんなのだ！"}
        }).encode()
        answer = self.bot.reply("こんにちは、好きな季節は？")
        self.assertIn("サンタもん", answer)
        self.assertNotIn("ずんだもん", answer)
        messages = json.loads(self.connection.request.call_args.args[2])["messages"]
        self.assertEqual(messages[0]["role"], "system")
        for fact in ("サンタもん", "クリスマスの妖精", "スパークガレージに住む",
                     "クリスマスの時だけ", "歌える", "ずんだもんって誰なのだ？"):
            self.assertIn(fact, messages[0]["content"])
        self.result.read.return_value = json.dumps({
            "message": {"content": "サンタモン：スパークガレの妖精なのだ！"}
        }).encode()
        self.assertEqual(self.bot.reply("もう少し教えて"), "スパークガレージの妖精なのだ！")

    def test_only_loopback_and_only_three_turns(self):
        for phrase in ["こんにちは", "ありがとう", "おはよう", "メリークリスマス"]:
            self.bot.reply(phrase)
        res = self.bot.reply("こんにちは、何が好き？", "今日は元気")
        self.assertEqual(res, "鈴の音が大好きなのだ！")
        self.http.assert_called_once_with("127.0.0.1", 11434, timeout=4)
        args = self.connection.request.call_args.args
        self.assertEqual(args[:2], ("POST", "/api/chat"))
        data = json.loads(args[2])
        self.assertEqual(data["model"], self.bot.model)
        self.assertIn("今日は元気", data["messages"][0]["content"])
        self.assertEqual(len(data["messages"]), 8)
        self.assertEqual(data["messages"][1]["content"], "ありがとう")
        self.bot.clear()
        self.bot.reply("前に何を話したっけ？")
        self.assertEqual(len(json.loads(self.connection.request.call_args.args[2])["messages"]), 2)

    def test_timeout(self):
        self.connection.getresponse.side_effect = TimeoutError()
        self.assertIn("のだ", self.bot.reply("何が好き？"))
        self.assertIn("TimeoutError", self.bot.last_error)
        self.connection.close.assert_called_once()
        self.bot.reply("ありがとう")
        self.assertFalse(self.bot.last_error)

    def test_physical_sensors(self):
        context = "機嫌は目が回る。チップ温度は24度。明るさは128/255。磁場は50マイクロテスラ。振られた回数は3回。"
        for question, expected in [
            ("いまどんな気分？", "目が回る"),
            ("今は何度かな？", "24度"),
            ("明るさを教えて", "128"),
            ("今の磁場の強さは？", "50マイクロテスラ"),
            ("何回振られた？", "3回"),
            ("サンタもん、何度？", "24度"),
        ]:
            self.assertIn(expected, self.bot.reply(question, context))
        self.assertIn("測れない", self.bot.reply("チップ温度は？"))
        self.http.assert_not_called()
        self.bot.reply("磁場って何？", context)
        self.http.assert_called_once()

    def test_no_redirect_or_invalid_response(self):
        for status, body in [(307, b""), (404, b""), (200, b"{}"), (200, b"not json")]:
            self.result.status = status
            self.result.read.return_value = body
            self.bot.reply("何が好き？")
            self.assertTrue(self.bot.last_error)
        self.assertEqual(self.connection.request.call_count, 4)


if __name__ == "__main__":
    unittest.main()
