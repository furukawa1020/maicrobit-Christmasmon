"""PC controls tested without a physical board or audio playback."""

from contextlib import nullcontext
import unittest
from unittest.mock import Mock, patch

from santa_chat import Chat
from play_requests import asks_chatter_status, interval_request, balance_request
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

    def test_balance_requires_three_stable_poses_even_when_tilted_or_shaken(self):
        self.assertTrue(balance_request("サンタもん、バランスゲーム！"))
        self.assertFalse(balance_request("バランスゲームはやめて"))
        c = self.chat
        with patch("santa_chat.time.monotonic", return_value=100) as timer:
            c.speak(None, None, "balance_game")
            def pose(x, z, ticks=8):
                self.frame.x, self.frame.z = x, z
                for _ in range(ticks):
                    timer.return_value += .1
                    c.update(self.frame)
                    c.idle()
            pose(0, 0)
            pose(0, -1600)
            pose(0, -1000, 3)
            timer.return_value += 1
            pose(0, -1000, 3)
            self.assertEqual(c.sensor_game.step, 0)
            pose(0, -1000)
            for i in range(10):
                pose(707 if i % 2 else -707, -707, 1)
            self.assertEqual(c.sensor_game.step, 1)
            pose(707, -707)
            self.assertEqual(c.sensor_game.step, 2)
            pose(0, -1000)
            self.assertIsNone(c.sensor_game)
            self.assertIn("歌って", c.jobs.get_nowait()[1])
            self.assertTrue(c.jobs.empty())

    def test_balance_timeout_cancel_and_disconnect(self):
        c = self.chat
        c.speak(None, None, "balance_game")
        self.command("cancel_listen")
        self.assertIsNone(c.sensor_game)
        c.speak(None, None, "balance_game")
        with patch("santa_chat.time.monotonic", return_value=c.sensor_game.deadline):
            c.idle()
        self.assertIsNone(c.sensor_game)
        c.speak(None, None, "balance_game")
        c.disconnect()
        self.assertIsNone(c.sensor_game)
        self.assertTrue(c.jobs.empty())

    def test_status_is_spoken_from_live_settings_without_changing_mode(self):
        for text in ("自動おしゃべりはオン？", "今自動おしゃべりはOFFですか", "自動おしゃべりあと何秒？"):
            self.assertTrue(asks_chatter_status(text), text)
        for text in ("自動おしゃべりオン", "自動おしゃべりをオフにして", "今何時？"):
            self.assertFalse(asks_chatter_status(text), text)
        c = self.chat
        self.assertIn("オン", c.chatter_status())
        c.auto = False
        self.assertIn("オフ", c.chatter_status())
        c.pause_until = 103.2
        c.request("自動おしゃべりオン？")
        with (patch("santa_chat.time.monotonic", return_value=100),
              patch("santa_chat.Brain") as brain, patch("santa_chat.Thread"),
              patch("santa_chat.engine", return_value=nullcontext("test")),
              patch("hearing.SpeechDetector"), patch("hearing.Hearing"),
              patch("santa_chat.synthesize", return_value=b"wav") as synth,
              patch("santa_chat.convert_voice", return_value=b"pcm"),
              patch.object(c.answers, "put", side_effect=lambda item: c.stop.set())):
            c.think()
            self.assertIn("あと4秒", synth.call_args.args[2])
            brain.return_value.reply.assert_not_called()
            self.assertTrue(c.commands.empty())
            self.assertFalse(c.auto)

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

    def test_minimum_gap_changes_autoplay_but_does_not_defer_questions(self):
        c = self.chat
        with patch("santa_chat.time.monotonic", return_value=100) as now:
            c.speak(None, None, interval_request("自動おしゃべりの間隔を十五秒にして"))
            self.assertEqual(c.chatter_gap, 15)
            playing = receive(wire())
            playing.flags |= 128 | 4
            c.update(playing)
            now.return_value = 103
            self.frame.done += 1
            c.update(self.frame)
            self.assertEqual(c.gap_until, 118)
            now.return_value = 117
            c.update(self.frame)
            c.idle()
            c.board.start_auto.assert_not_called()
            self.command("text", "何度？")
            c.idle()
            self.assertEqual(c.jobs.get_nowait()[1], "何度？")
            c.auto = False
            c.speak(None, None, interval_request("独り言の間隔を元に戻して"))
            self.assertFalse(c.auto)
            self.assertEqual(c.chatter_gap, 0)
        self.assertIsNone(interval_request("独り言の間隔を長くしないで"))
        self.assertEqual(interval_request("独り言の間隔を61秒にして").minimum, -1)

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
