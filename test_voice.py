"""声やキーボードで渡す日本語の質問を機器なしで試す。"""

import unittest
from unittest.mock import patch

from brain import Brain
from spoken_input import tidy_call


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        request = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = request.start()
        self.addCleanup(request.stop)

    def test_fillers_and_duplicate_calls_do_not_swallow_the_question(self):
        for phrase in ("えっと、サンタもん、今は何度？", "サンタもん、サンタもん、何度？",
                       "あのー、ねえ、さんたもん！サンタモン、何度？"):
            self.assertIn("21度", self.bot.reply(phrase, "チップ温度は21度。"))
        self.request.assert_not_called()
        for text in ("サンタもん、サンタもんって誰？", "「サンタもん、サンタもん、何度？」",
                     "あの、サンタもんの名前じゃない", "サンタもん、歌ってほしくない"):
            self.assertEqual(tidy_call(text), text)

    def test_spoken_sensor_numbers_respect_places_fraction_and_sign(self):
        context = "チップ温度は-3度。明るさは128/255。磁場は1340マイクロテスラ。振られた回数は12回。"
        for phrase, verdict in [
            ("明るさは百二十八以上？", "うん、"),
            ("明るさは五十パーセント以下？", "ううん、"),
            ("今のチップの温度はマイナス三点五度より高い？", "うん、"),
            ("磁場は千三百四十マイクロテスラ以上？", "うん、"),
            ("振った回数は十二回未満？", "ううん、"),
            ("明るさは一二八以下？", "うん、"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(self.bot.reply(phrase, context).startswith(verdict))
        self.request.assert_not_called()
        for text in ("明るさは二十十以上？", "温度は三点二十度以上？", "一昨日は何度？"):
            self.assertEqual(self.bot.reply(text, context), "雑談なのだ。")
