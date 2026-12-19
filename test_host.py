"""Exercise microphone, rehearsal and audience controls without hardware."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class HostTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("santa_chat.time.monotonic", return_value=100))
        c = self.chat = Chat()
        c.ready.set()
        c.can_hear = True
        c.board = Mock(port="sample", chatter=True, auto_muted=True)
        self.frame = receive(wire())
        c.update(self.frame)

    def do(self, name, value=None):
        self.chat.commands.put((name, value))
        self.chat.controls()

    def test_short_manual_answer(self):
        c = self.chat
        for size, mic in ((7, True), (8, False), (8, True)):
            c.phrases.reset()
            c.frame = self.frame
            self.do("listen")
            for i in range(size):
                c.update(replace(self.frame, seq=i+124))
            if not mic:
                c.update(replace(self.frame, seq=140, flags=0))
            self.do("listen")
            if not mic or size < 8:
                self.assertTrue(c.jobs.empty())
        self.assertEqual(c.jobs.get_nowait()[1], self.frame.audio * 8)
        self.assertTrue(c.jobs.empty())
