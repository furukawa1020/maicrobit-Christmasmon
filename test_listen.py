"""Manual capture and auto-play timing with synthetic 20 ms frames."""

import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from test_chat import receive, wire


class ListenTests(unittest.TestCase):
    def setUp(self):
        timer = patch("santa_chat.time.monotonic", return_value=100)
        self.now = timer.start()
        self.addCleanup(timer.stop)
        self.chat = Chat()
        self.chat.board = Mock(port="TEST", chatter=True)
        self.chat.can_hear = True
        self.chat.ready.set()
        self.quiet, self.voice = receive(wire()), receive(wire(800))
        self.quiet.audio = b"q" * 160
        self.voice.audio = b"v" * 160

    def command(self, key):
        self.chat.commands.put((key, None))
        self.chat.controls()

    def details(self):
        details = []
        while not self.chat.events.empty():
            key, value = self.chat.events.get_nowait()
            if key == "detail":
                details.append(value)
        return details

    def test_button_in_middle_of_speech_includes_onset_once(self):
        c = self.chat
        for f in [self.quiet]*10 + [self.voice]*14:
            c.update(f)
        self.command("listen")
        for _ in range(20):
            c.update(self.voice)
        self.command("listen")
        self.assertEqual(c.jobs.get_nowait()[1], self.quiet.audio*10 + self.voice.audio*34)
        self.assertTrue(c.jobs.empty())

    def test_lead_in_does_not_shorten_the_eight_seconds(self):
        c = self.chat
        for _ in range(120):
            c.update(self.voice)
        c.start_listen()
        for _ in range(399):
            c.update(self.quiet)
        self.assertTrue(c.jobs.empty())
        c.update(self.quiet)
        self.assertEqual(c.jobs.get_nowait()[1], self.voice.audio*100 + self.quiet.audio*400)

    def test_pre_onset_buffer_is_short_and_cleared_at_boundaries(self):
        c = self.chat
        for _ in range(40):
            c.update(self.quiet)
        c.start_listen()
        self.assertEqual(c.manual_audio, self.quiet.audio*25)
        c.cancel_listen()
        self.now.return_value += 1
        for flags in (0, 5, 133):
            c.update(self.voice)
            boundary = receive(wire())
            boundary.flags = flags
            c.update(boundary)
            self.assertFalse(c.phrases.pre)
            self.now.return_value += 1
        c.disconnect()
        self.assertFalse(c.phrases.take_lead())

    def test_escape_during_capture_or_pending_warmup(self):
        for warm in (True, False):
            with self.subTest(warm=warm):
                c = self.chat
                if not warm:
                    c.ready.clear()
                c.update(self.quiet)
                self.command("listen")
                for _ in range(22):
                    c.update(self.voice)
                if not warm:
                    self.command("listen")
                    self.assertIsNotNone(c.waiting_audio)
                self.command("cancel_listen")
                c.ready.set()
                c.idle()
                self.assertIsNone(c.manual_audio)
                self.assertIsNone(c.waiting_audio)
                self.assertTrue(c.jobs.empty())
                self.now.return_value += 1
        self.command("listen")
        for _ in range(12):
            c.update(self.voice)
        self.command("listen")
        self.assertEqual(c.jobs.get_nowait()[1], self.voice.audio*12)

    def test_cancel_then_immediately_restart_keeps_short_reply(self):
        c = self.chat
        c.update(self.quiet)
        self.command("listen")
        self.command("cancel_listen")
        c.update(self.quiet)
        self.command("listen")
        for _ in range(12):
            c.update(self.voice)
        self.command("listen")
        self.assertEqual(c.jobs.get_nowait()[1], self.voice.audio*12)
        self.assertTrue(c.jobs.empty())

    def test_f8_after_reply_captures_first_clean_frame_even_during_guard(self):
        c = self.chat
        c.update(self.quiet)
        c.resume()
        c.update(self.voice)
        self.assertFalse(c.phrases.pre)
        self.command("listen")
        placeholder = receive(wire())
        placeholder.flags |= 8
        c.update(placeholder)
        for _ in range(12):
            c.update(self.voice)
        self.command("listen")
        self.assertEqual(c.jobs.get_nowait()[1], self.voice.audio * 12)
        self.assertTrue(c.jobs.empty())

    def test_countdown_refreshes_once_per_second_and_ends_when_muted(self):
        c = self.chat
        c.update(self.quiet)
        self.command("listen")
        c.idle()
        self.assertIn("残り8秒", self.details()[0])
        self.now.return_value = 100.9
        c.idle()
        self.assertEqual(self.details(), [])
        self.now.return_value = 101.1
        c.idle()
        self.assertIn("残り7秒", self.details()[0])
        self.quiet.flags &= ~1
        c.update(self.quiet)
        c.idle()
        self.assertNotIn("残り", self.details()[0])
        self.assertIsNone(c.manual_audio)
        self.assertTrue(c.jobs.empty())

    def test_chatter_switch_does_not_discard_or_extend_manual_input(self):
        c = self.chat
        c.update(self.quiet)
        self.command("listen")
        for enabled in (False, True):
            for _ in range(12):
                c.update(self.voice)
            self.now.return_value += 2
            c.commands.put(("auto", enabled))
            c.controls()
            c.idle()
            self.assertEqual(c.auto, enabled)
            self.assertEqual(c.listen_until, 108)
            self.assertTrue(c.jobs.empty())
            c.board.start_auto.assert_not_called()
        self.now.return_value = 108
        c.update(self.voice)
        self.assertEqual(c.jobs.get_nowait()[1], self.quiet.audio + self.voice.audio * 25)
        self.assertTrue(c.jobs.empty())

    def test_persistent_noise_cannot_extend_the_grace_period_forever(self):
        c = self.chat
        c.phrases.detector = Mock()
        c.phrases.detector.feed.return_value = .01
        c.update(self.voice)
        c.idle()
        c.board.start_auto.assert_not_called()
        for i in range(1, 21):
            self.now.return_value = 100 + .02 * i
            c.update(self.voice)
            c.idle()
        c.board.start_auto.assert_called_once()

    def test_typing_defers_next_clip_but_keeps_listening(self):
        c = self.chat
        for now in (100, 102, 104):
            self.now.return_value = now
            c.commands.put(("typing", now))
            c.controls()
            c.update(self.quiet)
            c.idle()
        c.board.start_auto.assert_not_called()
        self.assertEqual(len(c.phrases.pre), 3)
        self.now.return_value = 107
        c.update(self.quiet)
        c.idle()
        c.board.start_auto.assert_called_once()
        c.auto_at = 130
        c.commands.put(("typing", 107))
        c.controls()
        self.assertEqual(c.auto_at, 130)

    def test_voice_detected_during_grace_blocks_autoplay(self):
        c = self.chat
        c.phrases.detector = Mock()
        c.phrases.detector.feed.return_value = .01
        c.update(self.voice)
        c.idle()
        c.phrases.detector.feed.return_value = .9
        for i in range(1, 30):
            self.now.return_value = 100 + .02 * i
            c.update(self.voice)
            c.idle()
        c.board.start_auto.assert_not_called()
        self.assertTrue(c.phrases.words)
