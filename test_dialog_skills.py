"""Local conversation skills, without Ollama or an actual microphone."""
import unittest
from unittest.mock import Mock

from brain import Brain


class DialogueSkills(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def test_shadow_passphrase(self):
        learn = "光の合言葉を覚えて"
        test = "光の合言葉は合ってる？"
        self.ask("明るさを覚えて", "明るさは0/255。")
        self.assertIn("先に", self.ask(test, "明るさは0/255。"))
        self.assertIn("覚えた", self.ask(learn, "明るさは20/255。"))
        self.assertIn("本体", self.ask(learn, "本体は未接続。"))
        self.assertIn("暗く", self.ask(test, "明るさは26/255。"))
        self.assertIn("明るく", self.ask(test, "明るさは12/255。"))
        self.assertIn("正解", self.ask(test, "明るさは15/255。"))
        self.assertIn("20増えた", self.ask("明るさは変わった", "明るさは20/255。"))
        self.bot.clear()
        self.assertIn("先に", self.ask(test, "明るさは20/255。"))
