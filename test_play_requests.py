"""会話の操作と遊びを接続機器なしで再現する。"""

import unittest
from unittest.mock import Mock, patch

from play_requests import TimedPause, pause_seconds
from santa_chat import Chat
from test_chat import receive, wire


class TimedPauseTests(unittest.TestCase):
    def setUp(self):
        clock = patch("santa_chat.time.monotonic", return_value=100)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        self.chat = Chat()
        self.chat.board = Mock(port="TEST", chatter=True)
        self.chat.update(receive(wire()))

    def do(self, key, value):
        self.chat.commands.put((key, value))
        self.chat.controls()

    def test_seconds_and_minutes(self):
        for text, value in [("サンタもん、３０秒静かにして！", 30), ("1分間だけ静かにして", 60),
                            ("三十秒しずかにして", 30), ("五分黙って", 300), ("0秒黙って", 0),
                            ("6分静かにして", 0), ("静かにして", None), ("1分黙ってないで", None),
                            ("1分静かにしてって言った？", None)]:
            self.assertEqual(pause_seconds(text), value, text)

    def test_punctuation_and_polite_requests_do_not_turn_pause_into_off(self):
        for ending in ("静かにして？", "静かにしてくれる？", "静かにして下さい", "だまって"):
            self.assertEqual(pause_seconds("30秒" + ending), 30)
        self.assertEqual(pause_seconds("1時間静かにして"), 0)
        self.assertEqual(pause_seconds("5分で何秒になる？"), None)

    def test_countdown_and_restart(self):
        self.chat.speak(None, None, TimedPause(30))
        self.now.return_value = 129.1
        self.chat.idle()
        self.assertIn("あと1秒", self.chat.status)
        self.assertFalse(self.chat.auto)
        self.now.return_value = 130
        self.chat.update(receive(wire()))
        self.chat.idle()
        self.assertTrue(self.chat.auto)
        self.chat.board.start_auto.assert_called_once()

    def test_pause_is_applied_before_advancing_to_next_question(self):
        c = self.chat
        c.ready.set()
        c.pending.append("何度？")
        c.speak(None, None, TimedPause(30))
        c.idle()
        self.assertEqual(c.jobs.get_nowait()[1], "何度？")
        self.assertFalse(c.auto)
        self.assertEqual(c.pause_until, 130)

    def test_typing_just_before_expiry_defers_the_next_clip(self):
        self.chat.speak(None, None, TimedPause(30))
        self.do("typing", 129.8)
        for now in (130, 133):
            self.now.return_value = now
            self.chat.update(receive(wire()))
            self.chat.idle()
            self.assertTrue(self.chat.auto)
            self.assertEqual(self.chat.board.start_auto.call_count, int(now == 133))

    def test_manual_mode_takes_precedence(self):
        self.chat.pause_for(0)
        self.assertTrue(self.chat.auto)
        self.chat.pause_for(30)
        self.do("auto", True)
        self.assertTrue(self.chat.auto)
        self.assertFalse(self.chat.pause_until)
        self.chat.pause_for(30)
        self.do("auto", False)
        self.chat.pause_for(20)
        self.now.return_value += 60
        self.chat.idle()
        self.assertFalse(self.chat.auto)
        self.assertFalse(self.chat.pause_until)
