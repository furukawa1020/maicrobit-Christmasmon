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
