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

    def test_change_percentage_uses_saved_light_not_full_scale(self):
        question = "明るさは何パーセント減った？"
        self.assertIn("覚えて", self.ask(question, "明るさは50/255。"))
        self.ask("明るさを覚えて", "明るさは0/255。")
        self.assertIn("もう一度", self.ask(question, "明るさは100/255。"))
        self.ask("明るさを覚えて", "明るさは60/255。")
        self.assertIn("16.7%減った", self.ask(question, "明るさは50/255。"))
        self.assertIn("測れない", self.ask(question, "本体は未接続。"))
        self.assertIn("150%増えた", self.ask(question, "明るさは150/255。"))
        self.assertIn("同じ", self.ask("明るさは何%増えた", "明るさは60/255。"))
        self.assertIn("100%減った", self.ask("明るさは何%変わった", "明るさは0/255。"))
        self.bot.clear()
        self.assertIn("覚えて", self.ask(question, "明るさは0/255。"))

    def test_spread_uses_only_retained_samples_and_tracks_undo(self):
        self.assertIn("メモして", self.ask("明るさのばらつき"))
        self.ask("温度をメモして", "チップ温度は-1度。")
        self.assertIn("あと一回", self.ask("温度の標準偏差は？"))
        self.ask("温度をメモして", "チップ温度は2度。")
        self.assertIn("母標準偏差は1.5度", self.ask("温度の標準偏差は？"))
        for value in (245, 4, 4, 4, 4, 9):
            self.ask("明るさをメモして", f"明るさは{value}/255。")
        self.assertIn("直近5回の母標準偏差は2", self.ask("明るさのばらつき"))
        self.ask("明るさの直近のメモを消して")
        self.assertIn("直近4回の母標準偏差は0", self.ask("明るさの標準偏差を教えて"))
        self.assertIn("1.5度", self.ask("温度のばらつき"))
