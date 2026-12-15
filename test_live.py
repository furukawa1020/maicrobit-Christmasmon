"""Live demo controls without a physical USB device."""
import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class LiveTests(unittest.TestCase):
    def setUp(self):
        c = self.chat = Chat()
        c.ready.set()
        c.can_hear = True
        c.board = Mock(port="TEST", chatter=True)
        self.frame = receive(wire())
        c.update(self.frame)

    def do(self, key, arg=None):
        self.chat.commands.put((key, arg))
        self.chat.controls()

    def test_hold_release_after_cancel_or_normal_f8_cannot_send(self):
        c = self.chat
        for via_escape in (True, False):
            self.do("hold", "begin")
            for _ in range(14):
                c.update(self.frame)
            if via_escape:
                self.do("cancel_listen")
            else:
                self.do("hold", "cancel")
            self.do("hold", "send")
            self.assertTrue(c.jobs.empty())
            self.assertIsNone(c.manual_audio)
        self.do("listen")
        self.do("hold", "begin")
        self.do("hold", "send")
        self.assertIsNotNone(c.manual_audio)
        self.do("cancel_listen")
        self.do("hold", "begin")
        for _ in range(15):
            c.update(self.frame)
        self.do("hold", "send")
        self.do("hold", "send")
        self.assertEqual(len(c.jobs.get_nowait()[1]), 15 * 160)
        self.assertTrue(c.jobs.empty())

    def test_manual_mode_ignores_room_speech_but_allows_deliberate_input(self):
        c = self.chat
        voice = receive(wire(900))
        self.do("toggle_manual")
        for _ in range(20):
            c.update(voice)
        self.assertFalse(c.phrases.words)
        self.assertFalse(c.phrases.pre)
        self.assertTrue(c.auto)
        c.idle()
        c.board.start_auto.assert_called_once()
        self.do("listen")
        self.assertEqual(len(c.manual_audio), 0)
        for _ in range(12):
            c.update(voice)
        self.do("listen")
        self.assertEqual(c.jobs.get_nowait()[1], voice.audio * 12)
        c.resume()
        c.resume_at = 0
        self.do("toggle_manual")
        for _ in range(10):
            c.update(voice)
        self.assertTrue(c.phrases.words)
