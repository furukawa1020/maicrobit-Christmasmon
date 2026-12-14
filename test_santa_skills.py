"""サンタもんの会話を、実機・モデル・ネットワークなしで試す。"""

from datetime import datetime
import unittest
from unittest.mock import patch

from brain import Brain


class SantaSkillsTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        request = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = request.start()
        self.addCleanup(request.stop)

    @patch("brain.datetime")
    def test_countdown_uses_calendar_days_and_rolls_into_next_year(self, clock):
        for day, phrase, expected in [
            (23, "サンタもん、クリスマスイブまであと何日？", "あと1日"),
            (24, "イヴまで何日？", "今日がクリスマスイブ"),
            (24, "クリスマスまであと何日ですか", "あと1日"),
            (25, "クリスマス当日までなんにち", "今日がクリスマス"),
            (25, "イブまであと何日", "あと365日"),
            (26, "クリスマスまで何日かな", "あと365日"),
        ]:
            with self.subTest(day=day, phrase=phrase):
                clock.now.return_value = datetime(2027, 12, day, 23, 59)
                self.assertIn(expected, self.bot.reply(phrase))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("クリスマスまでに何を作ろう？"), "雑談なのだ。")
