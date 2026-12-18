"""会話に入った時点の状態を使い、機器やモデルなしでやりとりを確かめる。"""

import unittest
from unittest.mock import Mock

from brain import Brain


class SpokenSkillTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("予期しないモデル呼び出し"))
        self.ask = self.bot.reply

    def test_distance_to_sensor_target_refreshes_in_either_direction(self):
        self.assertIn("あと20", self.ask("明るさは150まであといくつ？", "明るさは130/255。"))
        self.assertIn("ちょうど", self.ask("今は？", "明るさは150/255。"))
        self.assertIn("12超え", self.ask("もう一度測って", "明るさは162/255。"))
        self.assertIn("あと22度", self.ask("温度は二十度まであと何度", "チップ温度は-2度。"))
        self.assertIn("あと1.5度", self.ask("温度はマイナス三点五度まであと何度", "チップ温度は-5度。"))
        self.assertIn("あと2回", self.ask("振った回数は4回まであと何回", "振られた回数は2回。"))
        self.assertIn("整数", self.ask("振った回数は4.5回まであと何回"))
        self.assertIn("255", self.ask("明るさ256まであといくつ"))
        self.assertIn("単位", self.ask("明るさは20度まであと何度"))
        self.assertIn("測れない", self.ask("磁場は20まであといくつ", "本体は未接続。"))
