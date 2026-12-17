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

    def test_slow_warmup_uses_synthetic_prompt_and_separate_deadline(self):
        self.bot.reply("ありがとう")
        self.result.read.return_value = b'{"done":true,"done_reason":"length"}'
        self.assertTrue(self.bot.warmup())
        self.http.assert_called_with("127.0.0.1", 11434, timeout=180)
        payload = json.loads(self.connection.request.call_args.args[2])
        self.assertEqual(payload["options"]["num_predict"], 1)
        self.assertEqual(len(payload["messages"]), 2)
        self.assertNotIn("ありがとう", payload["messages"][1]["content"])
        self.result.read.return_value = json.dumps({"message": {"content": "赤が好きなのだ。"}}).encode()
        self.assertEqual(self.bot.reply("何色が好き？"), "赤が好きなのだ。")
        self.http.assert_called_with("127.0.0.1", 11434, timeout=4)
        turns = json.loads(self.connection.request.call_args.args[2])["messages"]
        self.assertEqual(len(turns), 4)
        self.assertEqual(turns[1]["content"], "ありがとう")

    def test_warmup_accepts_instant_replies_but_no_second_request(self):
        with patch.object(self.bot, "_request") as request:
            def during_load(*args, **kwargs):
                self.assertFalse(self.bot.warmup())
                self.assertIn("準備中", self.bot.reply("何色が好き？"))
                self.assertIn("準備中", self.bot.last_error)
                self.assertIn("ごきげん", self.bot.reply("どんな気分？", "機嫌はごきげん。"))
                self.assertFalse(self.bot.last_error)
                return {"done": True}
            request.side_effect = during_load
            self.assertTrue(self.bot.warmup())
            request.assert_called_once()
        self.assertIn("鈴の音", self.bot.reply("何色が好き？"))
        self.assertFalse(self.bot.last_error)

    def test_service_errors_have_different_recovery_steps(self):
        self.result.status = 404
        self.bot.reply("何色が好き？")
        self.assertIn("ollama pull " + self.bot.model, self.bot.last_error)
        self.result.status = 503
        self.bot.reply("何色が好き？")
        self.assertIn("HTTP 503", self.bot.last_error)
        self.connection.getresponse.side_effect = ConnectionRefusedError("secret")
        self.bot.reply("何色が好き？")
        self.assertIn("起動", self.bot.last_error)
        self.assertNotIn("secret", self.bot.last_error)
        self.assertEqual(self.connection.close.call_count, 3)

    def test_incomplete_and_oversized_replies_do_not_enter_history(self):
        msg = {"content": "途中で切れた文"}
        for raw in (b'[]', b'{}', b'not json', b'{"message":{"content":42}}',
                    json.dumps({"message": msg, "done": False}).encode(),
                    json.dumps({"message": msg, "done_reason": "length"}).encode(),
                    json.dumps({"message": msg, "error": "secret"}).encode(),
                    json.dumps({"message": msg}).encode().ljust(32769)):
            with self.subTest(size=len(raw)):
                self.result.read.return_value = raw
                self.assertNotIn("途中で切れた文", self.bot.reply("何色が好き？"))
                self.assertIn("もう一度", self.bot.last_error)
                self.assertNotIn("secret", self.bot.last_error)
        self.result.read.return_value = json.dumps({"message": {"content": "赤なのだ。"}}).encode()
        self.assertEqual(self.bot.reply("何色が好き？"), "赤なのだ。")
        self.assertFalse(self.bot.last_error)
        self.assertEqual(len(json.loads(self.connection.request.call_args.args[2])["messages"]), 2)

    @patch("brain.Thread")
    @patch("brain.monotonic")
    def test_reconnect_after_failed_warmup_is_throttled_and_unique(self, clock, thread):
        clock.return_value = 1
        self.connection.getresponse.side_effect = ConnectionRefusedError()
        self.assertFalse(self.bot.warmup())
        clock.return_value = 5
        self.bot.reply("どんな飾りにしよう？")
        self.assertIn("起動", self.bot.last_error)
        self.assertIn("やっほー", self.bot.reply("こんにちは"))
        self.http.assert_called_once()
        thread.assert_not_called()
        clock.return_value = 6
        self.bot.reply("何色が好き？")
        self.assertIn("準備中", self.bot.last_error)
        self.bot.reply("どんな雪が好き？")
        self.bot.clear()
        self.assertFalse(self.bot.warmup())
        thread.return_value.start.assert_called_once()
        self.connection.getresponse.side_effect = TimeoutError()
        self.assertFalse(thread.call_args.kwargs["target"]())
        self.bot.reply("何色が好き？")
        self.assertIn("TimeoutError", self.bot.last_error)
        clock.return_value = 11
        self.bot.reply("もうできた？")
        self.assertEqual(thread.return_value.start.call_count, 2)
        self.connection.getresponse.side_effect = None
        self.result.read.return_value = b'{"done":true}'
        self.assertTrue(thread.call_args.kwargs["target"]())
        self.result.read.return_value = json.dumps({"message": {"content": "雪なのだ。"}}).encode()
        self.assertEqual(self.bot.reply("白いものは？"), "雪なのだ。")
        self.assertFalse(self.bot.last_error)
        self.assertEqual(len(json.loads(self.connection.request.call_args.args[2])["messages"]), 2)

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

    def test_count_questions_are_about_the_board_not_every_shake(self):
        context = "振られた回数は17回。"
        for question in ("何回振った？", "ねえ、サンタもん。何回振られたの？", "本体を何回揺らした？",
                         "今までに何回ゆらされた？", "なんかいふられた？", "振られた回数は何回？",
                         "何回マイクロビットを振りましたか？", "揺らした回数を教えて"):
            with self.subTest(question=question):
                self.assertIn("17回", self.bot.reply(question, context))
        self.assertIn("測れない", self.bot.reply("何回揺らした？"))
        self.http.assert_not_called()
        for question in ("手を何回振った？", "何回手を振った？", "振り付けは何回踊った？",
                         "何回振れば怒る？", "旗を振った回数は？"):
            with self.subTest(question=question):
                self.assertIn("鈴の音", self.bot.reply(question, context))

    def test_room_temperature_is_not_the_chip_reading(self):
        context = "チップ温度は-3度。"
        for question in ("気温は？", "今の室温は何度ですか？", "部屋の温度を教えて", "外は何度？"):
            with self.subTest(question=question):
                answer = self.bot.reply(question, context)
                self.assertIn("測れない", answer)
                self.assertNotIn("-3", answer)
        for question in ("チップの温度は？", "本体の温度", "いま何度？"):
            self.assertIn("チップの温度は-3度", self.bot.reply(question, context))
        self.assertIn("測れない", self.bot.reply("チップの温度は？", "本体は未接続。"))
        self.http.assert_not_called()
        self.assertIn("鈴の音", self.bot.reply("室温と気温の違いは？", context))

    def test_only_spoken_words_reach_speech_and_history(self):
        content = "<think>ずんだもん\nという名前は避ける</think>（笑顔で）サンタもん：鈴を鳴らすのだ！"
        self.result.read.return_value = json.dumps({"message": {"content": content}}).encode()
        self.assertEqual(self.bot.reply("どんな音がする？"), "鈴を鳴らすのだ！")
        message = "サンタもん：【小声で】赤い花（ポインセチア）を飾るのだ。"
        self.result.read.return_value = json.dumps({"message": {"content": message}}).encode()
        self.assertEqual(self.bot.reply("何を飾る？"), "赤い花ポインセチアを飾るのだ。")
        sent = json.loads(self.connection.request.call_args.args[2])["messages"]
        self.assertEqual(sent[-2]["content"], "鈴を鳴らすのだ！")

    def test_model_does_not_invent_the_listeners_turn(self):
        for marker in ("ユーザー：", "あなた:", "  User: ", "**Human:**", "- 聞き手："):
            with self.subTest(marker=marker):
                content = "サンタもん：雪が好きなのだ！\r\n" + marker + "ずんだもん？\nサンタもん：続きなのだ。"
                self.result.read.return_value = json.dumps({"message": {"content": content}}).encode()
                self.assertEqual(self.bot.reply("何が好き？"), "雪が好きなのだ！")
                self.assertEqual(self.bot._turns[-1][1], "雪が好きなのだ！")
        for content in ("「ユーザー：」は話者名なのだ。", "「たとえば\nユーザー：こんにちは」なのだ。"):
            self.result.read.return_value = json.dumps({"message": {"content": content}}).encode()
            self.assertIn("ユーザー", self.bot.reply("何の記号？"))
        self.bot.clear()
        self.result.read.return_value = json.dumps({"message": {"content": "ユーザー：雪は好き？"}}).encode()
        self.assertNotIn("雪", self.bot.reply("何が好き？"))
        self.assertTrue(self.bot.last_error)
        self.assertFalse(self.bot._turns)

    def test_spoken_numbers_preserve_meaning_and_dates(self):
        for raw, spoken in [
            ("チップは-3.5℃なのだ。", "チップはマイナス3.5℃なのだ。"),
            ("−4度から－２度なのだ。", "マイナス4度からマイナス２度なのだ。"),
            ("ケーキの1/2と3／4なのだ。", "ケーキの2分の1と4分の3なのだ。"),
            ("クリスマスは12/25なのだ！", "クリスマスは12月25日なのだ！"),
            ("今日は1/2なのだ。", "今日は1月2日なのだ。"),
            ("次は2027/12/24だよ。", "次は2027年12月24日だよ。"),
            ("USB-2と1/0なのだ。", "USB-2と1/0なのだ。"),
        ]:
            with self.subTest(raw=raw):
                self.result.read.return_value = json.dumps({"message": {"content": raw}}).encode()
                self.assertEqual(self.bot.reply("どう読む？"), spoken)
                self.assertEqual(self.bot._turns[-1][1], spoken)

    def test_spoken_clock_keeps_minutes_seconds_and_distinguishes_ratios(self):
        for raw, expected in (
                ("今日は12/24、15:30に集合！", "今日は12月24日、15時30分に集合！"),
                ("午前９：０５なのだ。", "午前9時5分なのだ。"),
                ("00:00から23:59:59だよ。", "0時0分から23時59分59秒だよ。"),
                ("比率は1:20なのだ。", "比率は1対20なのだ。"),
                ("比は２：３だよ。", "比は２対３だよ。"),
                ("25:00と8:61だよ。", "25コロン00と8コロン61だよ。"),
                ("8:15:60だよ。", "8コロン15コロン60だよ。")):
            with self.subTest(raw=raw):
                self.result.read.return_value = json.dumps({"message": {"content": raw}}).encode()
                self.assertEqual(self.bot.reply("どう読む？"), expected)
                self.assertEqual(self.bot._turns[-1][1], expected)

    def test_incomplete_model_annotations_are_never_spoken(self):
        for content in ("<think>まだ途中", "まだ途中</think>返事", "<think>途中<think>途中</think>返事",
                        "<think>まだ途中</think>（笑顔で）"):
            with self.subTest(content=content):
                self.result.read.return_value = json.dumps({"message": {"content": content}}).encode()
                self.assertNotIn("途中", self.bot.reply("どんな音がする？"))
                self.assertTrue(self.bot.last_error)
                self.assertEqual(len(json.loads(self.connection.request.call_args.args[2])["messages"]), 2)

    def test_generated_speech_keeps_two_whole_sentences_up_to_forty_characters(self):
        first = "赤い鈴が好きなのだ！"
        second = "雪が降ったら鳴らすのだ。"
        quote = "「メリークリスマス！」って叫ぶのだ！！"
        exact = "星" * 39 + "。"
        for raw, expected in ((first + second + "一緒に歌う？", first + second),
                              (first + "雪" * 32 + "。", first),
                              (quote + second + "三文目なのだ。", quote + second),
                              ("うん！" + exact, exact), (exact, exact),
                              ("雪" * 41 + "。" + first, first),
                              ("「" + first + second + "もう一曲！」", first + second)):
            with self.subTest(raw=raw):
                self.result.read.return_value = json.dumps({"message": {"content": raw}}).encode()
                self.assertEqual(self.bot.reply("どんな鈴？"), expected)
                self.assertEqual(self.bot._turns[-1][1], expected)
                self.assertLessEqual(len(expected), 40)

    def test_an_unbroken_overlong_reply_is_not_read_or_remembered(self):
        long_text = "とても" * 15 + "好きなのだ。"
        self.result.read.return_value = json.dumps({"message": {"content": long_text}}).encode()
        self.assertNotIn("とても", self.bot.reply("どのくらい好き？"))
        self.assertTrue(self.bot.last_error)
        self.assertFalse(self.bot._turns)

    def test_no_redirect_or_invalid_response(self):
        for status, body in [(307, b""), (404, b""), (200, b"{}"), (200, b"not json")]:
            self.result.status = status
            self.result.read.return_value = body
            self.bot.reply("何が好き？")
            self.assertTrue(self.bot.last_error)
        self.assertEqual(self.connection.request.call_count, 4)


if __name__ == "__main__":
    unittest.main()
