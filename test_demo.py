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

    def test_padding_is_excluded_from_auto_recognition_and_f8_preroll(self):
        c = self.chat
        voice = receive(wire(850))
        for _ in range(12):
            c.update(voice)
        self.assertTrue(c.phrases.words)
        self.frame.flags |= 8
        for _ in range(50):
            c.update(self.frame)
        self.assertTrue(c.jobs.empty())
        self.command("listen")
        self.assertEqual(c.manual_audio, b"")
        c.update(voice)
        c.update(self.frame)
        self.assertEqual(c.manual_audio, voice.audio)

    def test_replay_reuses_audio_without_new_jobs_or_playback_during_capture(self):
        c = self.chat
        c.speak(b"wav", b"pcm")
        c.resume()
        self.command("listen")
        self.command("replay_reply")
        self.assertIsNotNone(c.manual_audio)
        c.board.send_voice.assert_called_once()
        self.command("cancel_listen")
        self.command("speaker", "pc")
        with patch("santa_chat.Thread") as thread:
            self.command("replay_reply")
            self.assertTrue(c.pc_talking)
            with patch("santa_chat.winsound.PlaySound") as sound:
                thread.call_args.kwargs["target"]()
                self.assertEqual(sound.call_args.args[0], b"wav")
        self.assertTrue(c.jobs.empty())
        self.command("clear")
        self.assertIsNone(c.last_spoken)
        self.command("replay_reply")
        self.assertFalse(c.busy)
