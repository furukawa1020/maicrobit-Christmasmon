"""PC controls tested without a physical board or audio playback."""

import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()
        self.chat.ready.set()
        self.chat.can_hear = True
        self.chat.board = Mock(port="TEST", chatter=True)
        self.frame = receive(wire())
        self.chat.update(self.frame)

    def command(self, name, arg=None):
        self.chat.commands.put((name, arg))
        self.chat.controls()

    def test_text_survives_disconnect_on_stop_or_thinking_cue(self):
        c = self.chat
        c.board.io.write.side_effect = OSError("unplugged")
        with self.assertRaises(OSError):
            self.command("text", "一問目")
        c.board.io.write.side_effect = [1, OSError("unplugged")]
        self.command("text", "二問目")
        with self.assertRaises(OSError):
            c.idle()
        self.assertTrue(c.jobs.empty())
        c.disconnect()
        for question in ("一問目", "二問目"):
            c.idle()
            c.idle()
            self.assertEqual(c.jobs.get_nowait()[1], question)
            c.resume()
        self.assertFalse(c.pending)
        self.assertTrue(c.jobs.empty())
