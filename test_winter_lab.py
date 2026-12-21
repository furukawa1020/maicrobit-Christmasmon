"""Exercise local dialogue with paired and missing board values."""
from unittest import TestCase
from unittest.mock import Mock

from brain import Brain


def frame(light, field):
    return f"明るさは{light}/255。磁場は{field}マイクロテスラ。"


class LabTests(TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def record(self, *points):
        for point in points:
            self.ask("同時に測って", frame(*point))

    def test_samples_are_aligned_and_capped(self):
        for data in ("", frame(256, 50), frame(33, -1), "明るさは10/255。"):
            self.assertIn("両方", self.ask("同時に測って", data))
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
        self.record(*((i, 50-i) for i in range(21)))
        self.assertIn("明るさは1、磁場は49", self.ask("実験ノートの一番目は"))
        self.assertIn("明るさは20、磁場は30", self.ask("実験ノートの二十番を読んで"))
        self.assertIn("20組", self.ask("実験ノートの0番は"))
        self.ask("実験ノートを消して")
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
        self.record((1, 2))
        self.bot.clear()
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
