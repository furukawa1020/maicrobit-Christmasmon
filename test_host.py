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

    def process(self, source, transcript=""):
        from test_live import LiveTests
        c = self.chat
        c.stop.clear()
        c.request(source)
        reply, synth, brain = LiveTests.process(self, lambda _: transcript)
        return reply[-1], synth, brain

    def test_question_survives_empty_skipped_or_unconfirmed_input(self):
        from santa_chat import QUIPS, AddressedAudio
        c = self.chat
        clip = next(n for n, text in QUIPS.items() if "リクエスト" in text)
        c.last_auto = clip
        for source, text in [(b"empty", ""), (AddressedAudio(b"room"), "会場の声")]:
            self.process(source, text)
            self.assertEqual(c.last_auto, clip)
        self.do("toggle_review")
        self.process(b"answer", "はい")
        self.assertEqual(c.last_auto, clip)
        song, synth, _ = self.process("はい")
        self.assertIn(song.title, ("ジングルベル", "スパークガレージの星"))
        synth.assert_not_called()
        self.assertIsNone(c.last_auto)

    def test_cancelled_recognition_never_restores_old_question(self):
        from test_live import LiveTests
        c = self.chat
        c.last_auto = 15
        c.request(b"first")
        LiveTests.process(self, lambda _: self.do("clear"))
        self.assertIsNone(c.last_auto)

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
