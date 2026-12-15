"""会話の流れと本体から届いたデータを、実機やモデルなしで検証する。"""

import unittest
from unittest.mock import patch

from brain import Brain


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        mock = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def test_now_refreshes_only_the_last_sensor_question(self):
        say = self.bot.reply
        before = "チップ温度は22度。明るさは180/255。"
        after = "チップ温度は23度。明るさは0/255。"
        self.assertIn("180", say("サンタもん、明るさを教えて", before))
        self.assertIn("今は0", say("今は？", after))
        self.assertIn("今は0", say("もう一度言って", before))
        self.assertIn("測れない", say("今はどう？", "本体は未接続。"))
        self.assertIn("180", say("もう一度測って", before))
        self.assertIn("22度", say("温度と明るさは？", before))
        self.assertEqual(say("いまは？", after), "チップ温度は23度。明るさは0。")
        self.request.assert_not_called()
        say("ありがとう")
        self.assertEqual(say("今は？", after), "雑談なのだ。")
        say("温度は？", before)
        self.bot.remember("歌って", "歌ったのだ！")
        self.assertEqual(say("今は？", after), "雑談なのだ。")
        say("温度は？", before)
        self.bot.clear()
        self.assertEqual(say("今は？", after), "雑談なのだ。")

    def test_light_percent_uses_the_raw_fraction_and_not_rounded_display(self):
        say = self.bot.reply
        self.assertIn("約0%", say("明るさは何パーセント？", "明るさは0/255。"))
        self.assertIn("約100%", say("今は？", "明るさは255/255。"))
        self.assertIn("約49.8%", say("明るさは何％？", "明るさは127/255。"))
        for phrase, light, verdict in [
            ("明るさは50%以上？", 127, "ううん、"),
            ("明るさは５０パーセント以上？", 128, "うん、"),
            ("明るさは49.8%以下？", 127, "ううん、"),
            ("明るさは100％未満？", 255, "ううん、"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(say(phrase, f"明るさは{light}/255。").startswith(verdict))
        self.assertIn("測れない", say("明るさは何パーセント？"))
        self.assertIn("100パーセント", say("明るさは101%以上？", "明るさは255/255。"))
        self.request.assert_not_called()
        self.assertEqual(say("明るさを50%にして", "明るさは128/255。"), "雑談なのだ。")
