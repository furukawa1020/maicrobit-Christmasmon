"""Local dialogue skills exercised through the application's conversation brain."""
import unittest
from unittest.mock import Mock, patch

from brain import Brain


class ConversationSkills(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def test_condition_count_is_scoped_to_retained_measurements(self):
        query = "明るさのメモで百未満は何回？"
        self.assertIn("まだない", self.ask(query))
        for n in (1, 99, 100, 101, 100, 0):
            self.ask("明るさをメモして", f"明るさは{n}/255。")
        self.assertIn("5回のうち、当てはまるのは2回", self.ask(query))
        self.assertIn("のは4回", self.ask("明るさの測定メモのうち100以下は何回？"))
        self.ask("明るさの最後のメモを消して")
        self.assertIn("のは1回", self.ask(query))
        self.ask("温度をメモして", "チップ温度は-5度。")
        self.assertIn("のは1回", self.ask("温度のメモでマイナス五度以上は何回？"))
        self.assertIn("のように", self.ask("温度のメモで1回以上は何回？"))
        self.assertIn("のは0回", self.ask("温度のメモで0度以上は何回？"))

    def test_calibrated_shade(self):
        query = "影は何パーセント？"
        self.assertIn("測れない", self.ask(query))
        self.ask("明るい方を覚えて", "明るさは180/255。")
        self.assertIn("両方", self.ask(query, "明るさは50/255。"))
        self.ask("暗い方を覚えて", "明るさは170/255。")
        self.assertIn("明暗の差", self.ask(query, "明るさは170/255。"))
        self.ask("暗い方を覚えて", "明るさは20/255。")
        self.ask("明るさを覚えて", "明るさは150/255。")
        self.ask("明るい方を覚えて", "未接続")
        for level, percent in [(240, 0), (180, 0), (100, 50), (60, 75), (0, 100)]:
            self.assertIn(f"約{percent}パーセント", self.ask(query, f"明るさは{level}/255。"))
        self.bot.clear()
        self.assertIn("両方", self.ask(query, "明るさは50/255。"))
