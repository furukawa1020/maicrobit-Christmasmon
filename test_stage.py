"""Live presentation controls with a simulated micro:bit."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class StageTests(unittest.TestCase):
    def setUp(self):
        c = self.chat = Chat()
        self.clock = self.enterContext(patch("santa_chat.time.monotonic", return_value=100))
        c.board = Mock(chatter=True, auto_muted=True, port="test")
        c.ready.set()
        c.can_hear = True
        self.frame = receive(wire())
        c.update(self.frame)

    def do(self, key, value=None):
        self.chat.commands.put((key, value))
        self.chat.controls()

    def test_auto_explanation_follows_the_longest_wait(self):
        c = self.chat
        c.typing_until, c.gap_until = 103, 108.1
        self.do("auto_reason")
        self.assertIn("あと約9秒", c.events.queue[-1][1])
        c.idle()
        c.board.start_auto.assert_not_called()
        self.clock.return_value = 109
        self.assertIn("データ", c.auto_blocker(109))
        c.update(self.frame)
        self.assertEqual(c.auto_blocker(109), "")
        c.idle()
        c.board.start_auto.assert_called_once()

    def test_board_states_explain_why_it_is_quiet(self):
        c = self.chat
        for mood, word in ((3, "ロゴ"), (4, "明るい")):
            c.update(replace(self.frame, mood=mood))
            self.assertIn(word, c.auto_blocker(100))
            c.idle()
        c.board.start_auto.assert_not_called()
        c.disconnect()
        self.assertIn("USB", c.auto_blocker(100))
        self.do("auto", False)
        self.assertIn("オフ", c.auto_blocker(100))
