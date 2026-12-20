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

    def test_questions_only_has_its_own_cycle(self):
        from chatter import PROMPTS
        from play_requests import auto_selection
        c = self.chat
        self.do("auto", False)
        c.speak(None, None, self.process("自動おしゃべりを質問だけにして")[0])
        self.assertFalse(c.auto)
        self.assertEqual(c.auto_content, "質問")
        picks = [c.rotation.next_clip(c.auto_content) for _ in range(len(PROMPTS)*3)]
        for i in range(0, len(picks), len(PROMPTS)):
            self.assertCountEqual(picks[i:i+len(PROMPTS)], PROMPTS)
        self.assertTrue(all(a != b for a, b in zip(picks, picks[1:])))
        self.assertEqual(c.rotation.until_song, 2)
        self.assertFalse(c.rotation.remaining)
        self.assertIsNone(auto_selection("自動おしゃべりを質問だけにしないで"))

    def test_rehearsal_requires_opt_in_and_counts_only_completed_audio(self):
        from chatter import QUIPS, SONGS, recording
        for clip in (*QUIPS, *SONGS):
            self.assertTrue(recording(clip)[0].is_file())
        c = self.chat
        c.disconnect()
        c.auto_remaining = 2
        c.chatter_gap = 9
        with patch("santa_chat.winsound.PlaySound") as play:
            c.idle()
            self.assertFalse(c.busy)
            self.do("rehearsal")
            self.do("typing", 100)
            c.idle()
            self.assertFalse(c.busy)
            self.clock.return_value = 104
            c.idle()
            c.idle()
            self.assertTrue(c.busy)
            self.assertEqual(c.auto_remaining, 2)
            result = c.answers.get(timeout=3)
            self.assertIn("hey.wav", play.call_args.args[0])
            c.speak(*result[1:])
            self.assertEqual(c.auto_remaining, 1)
            self.assertEqual(c.auto_at, 113)
            self.clock.return_value = 113
            c.auto_content = "歌"
            c.idle()
            c.board = Mock(chatter=True, port="test")
            c.update(self.frame)
            c.idle()
            c.board.start_auto.assert_not_called()
            c.speak(*c.answers.get(timeout=3)[1:])
            self.assertFalse(c.auto)
            self.assertEqual(play.call_count, 2)

    def test_rehearsal_stops_after_playback_failure(self):
        c = self.chat
        c.disconnect()
        self.do("rehearsal")
        c.pause_for(10)
        c.idle()
        self.assertFalse(c.busy)
        self.clock.return_value = 111
        with patch("santa_chat.winsound.PlaySound", side_effect=RuntimeError("silent")):
            c.idle()
            c.speak(*c.answers.get(timeout=3)[1:])
        self.assertFalse(c.rehearsal)
        self.assertFalse(c.pc_talking)

    def test_responses_are_tied_to_the_actual_prompt(self):
        from chatter import FIRST_QUIP, LINES, call_response
        for prompt, answer, result in (("echo", "クリスマス！", "そろった"),
                                       ("snowman", "ニンジン", "トナカイ"),
                                       ("snowman", "エビフライ", "エビフライ"),
                                       ("gift", "うん", "箱")):
            clip = FIRST_QUIP + tuple(LINES).index(prompt)
            self.chat.last_auto = clip
            _, synth, brain = self.process(b"response", answer)
            self.assertIn(result, synth.call_args.args[2])
            brain.reply.assert_not_called()
            brain.remember.assert_called_once()
            self.assertIsNone(call_response(None, answer))
            self.assertIsNone(call_response(clip, answer + "って何？"))

    def test_settings_summary_is_read_only_and_matches_the_mode(self):
        from play_requests import asks_settings
        c = self.chat
        self.do("auto", False)
        c.rotation.set_frequency(5)
        c.answer_wait = 9
        c.chatter_gap = 12
        _, synth, brain = self.process("自動おしゃべりの設定は？")
        for word in ("オフ", "最低12秒", "5回ごと", "9秒待つ"):
            self.assertIn(word, synth.call_args.args[2])
        brain.reply.assert_not_called()
        self.assertFalse(c.auto)
        self.assertEqual(c.rotation.until_song, 5)
        c.auto_content = "歌"
        _, synth, _ = self.process(b"speech", "サンタもん、自動おしゃべりの設定を教えて")
        self.assertIn("歌だけ", synth.call_args.args[2])
        self.assertNotIn("質問", synth.call_args.args[2])
        self.assertFalse(asks_settings("自動おしゃべりの設定は変えないで"))

    def test_lyric_search_does_not_replace_last_song_or_sing(self):
        from carols import Repertoire, BELLS
        songs = Repertoire()
        songs.last = BELLS
        self.assertIn("スパークガレージの星", songs.describe("「星がふる」ってどの曲？"))
        self.assertIn("ジングルベル", songs.describe("そりに乗りこみって何の歌？"))
        self.assertIn("長く", songs.describe("星ってどの曲？"))
        self.assertIn("見つから", songs.describe("歌詞にない言葉ってどの歌？"))
        self.assertIsNone(songs.describe("星がふるね"))
        self.assertIs(songs.choose("アンコール"), BELLS)
        song, synth, _ = self.process(b"fragment", "サンタもん、星の空ってどの曲？")
        self.assertIsNone(song)
        self.assertIn("ジングルベル", synth.call_args.args[2])

    def test_bell_replay_uses_the_last_four_notes_only(self):
        from concert import Performance, bell_replay
        import io
        import wave
        c = self.chat
        self.assertIsNone(bell_replay("ジングルベルをもう一度"))
        self.assertIsNone(bell_replay("ベルを輪唱しないで"))
        self.assertIsNone(self.process("ベルをもう一度")[0])
        c.bell_notes = (81, 79, 76, 72)
        first, _, _ = self.process("ベルをもう一度")
        canon, _, _ = self.process(b"reply", "ベルを輪唱して")
        self.assertIsInstance(first, Performance)
        self.assertEqual(first.notes, canon.notes)
        self.assertFalse(first.canon)
        self.assertTrue(canon.canon)
        with wave.open(io.BytesIO(first.render())) as a, wave.open(io.BytesIO(canon.render())) as b:
            self.assertEqual(b.getnframes()-a.getnframes(), a.getframerate())
        self.assertEqual(c.bell_notes, (81, 79, 76, 72))
        self.do("clear")
        self.assertFalse(c.bell_notes)

    def test_answer_window_is_also_for_buttons_and_typing(self):
        from chatter import PROMPTS
        for mic, manual, ready in [(1, True, True), (0, False, True), (1, False, False)]:
            c = self.chat
            c.can_hear, c.manual_only = ready, manual
            c.answer_wait = 11
            c.auto_at = c.listen_until = 0
            c.frame = None
            c.update(replace(self.frame, flags=mic | 132, clip=PROMPTS[0], level=0))
            c.update(replace(self.frame, flags=mic, done=self.frame.done + 1))
            self.assertEqual(c.auto_at, 111)
            self.assertEqual(c.listen_until, 0)
            c.auto_at = 0
            c.update(replace(self.frame, flags=mic | 132, clip=15, level=0))
            c.update(replace(self.frame, flags=mic, done=self.frame.done + 1))
            self.assertLess(c.auto_at, 102)

    def test_listening_help_does_not_change_capture_or_share_content(self):
        c = self.chat
        c.require_name = True
        c.phrases.sensitivity = 1
        self.do("listening_report")
        self.assertIn("小声向け", c.events.queue[-1][1])
        self.assertIn("サンタもん", c.events.queue[-1][1])
        self.do("toggle_manual")
        self.assertIn("Ctrl＋L", c.listening_report())
        self.do("listen")
        c.manual_audio.extend(b"private")
        self.assertIn("録音中", c.listening_report())
        self.assertNotIn("private", c.listening_report())
        self.assertTrue(c.manual_audio.endswith(b"private"))
        self.do("cancel_listen")
        c.can_hear = False
        self.assertIn("F9", c.listening_report())
        c.frame = replace(self.frame, flags=0)
        self.assertIn("OFF", c.listening_report())
        c.disconnect()
        self.assertIn("USB", c.listening_report())

    def test_repeated_prompt_still_accepts_an_answer_and_never_counts_as_auto(self):
        from chatter import FIRST_QUIP, LINES, repeat_quip
        from santa_chat import RepeatedQuip
        c = self.chat
        clip = FIRST_QUIP + tuple(LINES).index("echo")
        c.update(replace(self.frame, flags=133, clip=clip, level=0))
        c.update(replace(self.frame, done=self.frame.done+1))
        c.auto_remaining = 3
        song, _, _ = self.process("さっきの独り言をもう一度")
        self.assertEqual(song, RepeatedQuip(clip))
        c.speak(b"wav", b"pcm", song)
        c.board.send_voice.assert_called_once()
        c.update(replace(self.frame, flags=5))
        c.update(self.frame)
        self.assertEqual(c.last_auto, clip)
        self.assertEqual(c.auto_remaining, 3)
        _, synth, _ = self.process("クリスマス！")
        self.assertIn("そろった", synth.call_args.args[2])
        self.do("clear")
        self.assertIsNone(c.last_quip)
        self.assertFalse(repeat_quip("独り言を繰り返さないで"))

    def test_wav_draft_never_executes_without_enter(self):
        from pathlib import Path
        from test_live import LiveTests
        c = self.chat
        c.disconnect()
        self.do("voice_file", "hello.wav")
        self.assertEqual(c.jobs.queue[0][1], Path("hello.wav"))
        self.assertEqual(c.recognizing_turn, c.turn)
        with patch("usb_media.microphone_input", create=True, return_value=(b"mic", "")) as load:
            reply, synth, brain = LiveTests.process(self, lambda _: "歌って")
        load.assert_called_once_with(Path("hello.wav"))
        self.assertIn(("review", "歌って"), c.events.queue)
        self.assertIsNone(reply[-1])
        self.assertTrue(c.review_pending)
        self.assertFalse(c.review_audio)
        synth.assert_not_called()
        brain.reply.assert_not_called()
        self.assertIsNone(c.recognizing_turn)
        self.do("voice_file", "next.wav")
        self.assertTrue(c.jobs.empty())

    def test_bad_voice_file_releases_the_turn(self):
        from pathlib import Path
        with patch("usb_media.microphone_input", create=True, side_effect=ValueError("10秒以内")):
            self.process(Path("long.wav"))
        self.assertTrue(any("10秒以内" in s for k, s in self.chat.events.queue if k == "info"))
        self.assertFalse(self.chat.review_pending)
        self.assertIsNone(self.chat.recognizing_turn)

    def test_drum_replay_retains_only_completed_beats(self):
        from concert import drum_replay
        from host_games import LightDrums
        c = self.chat
        self.assertIsNone(self.process("ドラムをもう一度")[0])
        c.sensor_game = LightDrums(100)
        c.sensor_game.hits = [1., 1.5, 2.25, 2.75]
        c.sensor_game.success = "完成"
        c.play_sensor_game(100)
        original = c.jobs.get_nowait()[1]
        c.sensor_game = LightDrums(100)
        c.sensor_game.hits = [5.]
        self.do("cancel_listen")
        replay = self.process(b"again", "光のドラムをもう一度")[0]
        self.assertEqual(replay.hits, (0., .5, 1.25, 1.75))
        self.assertEqual(replay.render(), original.render())
        self.assertFalse(drum_replay("光のドラムを再生しないで"))
        self.do("clear")
        self.assertFalse(c.drum_hits)

    def test_ensemble_follows_measured_beats_and_keeps_each_part(self):
        from concert import Performance, ensemble_request
        from board import convert_voice
        from scipy.io import wavfile
        import io
        import numpy as np
        c = self.chat
        c.bell_notes = (72, 76, 79, 81)
        self.assertIsNone(self.process("ベルとドラムを合奏して")[0])
        self.assertIn(("info", "まず「光のドラム」を完成させてね。"), c.events.queue)
        c.drum_hits = (0, .4, 1.25, 2.6)
        song, _, _ = self.process(b"perform", "ベルとドラムを合奏して")
        self.assertEqual(song.notes, c.bell_notes)
        self.assertEqual(song.hits, c.drum_hits)
        rate, data = wavfile.read(io.BytesIO(song.render()))
        self.assertEqual(len(data), round(3.6 * rate))
        for t in c.drum_hits:
            at = round(rate*t)
            self.assertGreater(abs(data[at:at+500]).max(), 10000)
        self.assertLessEqual(abs(data).max(), 27000)
        self.assertTrue(convert_voice(Performance("slow", c.bell_notes, hits=(0, 3, 6, 9)).render()))
        self.assertFalse(ensemble_request("ベルとドラムを合奏しないで"))

    def test_four_spoken_notes_become_the_current_melody(self):
        from concert import bell_notes_request
        c = self.chat
        self.assertIsNone(bell_notes_request("ベルで作曲"))
        self.assertIsNone(bell_notes_request("ベルでドレミファを演奏しないで"))
        self.assertEqual(bell_notes_request("ベルでれ・ふぁ・ら・しを鳴らして"), (74, 77, 81, 83))
        self.assertEqual(bell_notes_request("ベルでドミソフラを弾いて"), ())
        song = self.process(b"notes", "ベルでド、ミ、ソ、ラを演奏して！")[0]
        self.assertTrue(song.remember)
        self.assertFalse(c.bell_notes)
        c.speak(song.render(), b"pcm", song)
        self.assertEqual(c.bell_notes, (72, 76, 79, 81))
        c.resume()
        self.assertIsNone(self.process("ベルでレミソを弾いて")[0])
        self.assertEqual(self.process("ベルを輪唱して")[0].notes, song.notes)

    def test_bell_tempo_changes_onsets_only_for_this_performance(self):
        from concert import bell_tempo
        import io
        import numpy as np
        from scipy.io import wavfile
        c = self.chat
        c.bell_notes = (72, 77, 79, 81)
        c.drum_hits = (0, .4, .7, 1.25)
        song = self.process("ベルをテンポ九十で演奏して")[0]
        rate, audio = wavfile.read(io.BytesIO(song.render()))
        self.assertEqual(len(audio), 3*rate)
        for i, key in enumerate(c.bell_notes):
            start = round(i*rate*60/90)
            hz = np.argmax(abs(np.fft.rfft(audio[start:start+rate//2]))) * 2
            self.assertAlmostEqual(hz, 440 * 2**((key-69)/12), delta=2)
        self.assertEqual(self.process("ベルをもう一度")[0].bpm, 120)
        self.assertEqual(c.drum_hits, (0, .4, .7, 1.25))
        for tempo in (39, 40, 200, 201):
            self.assertEqual(bell_tempo(f"ベルをBPM{tempo}で弾いて"), tempo if 40 <= tempo <= 200 else 0)
        self.assertIsNone(self.process("ベルをテンポ201で演奏して")[0])

    def test_only_generated_performances_reach_export(self):
        from concert import Performance
        c = self.chat
        c.speaker = "board"
        song = Performance("演奏", (72, 76, 79, 81))
        wav = song.render()
        c.speak(b"conversation", b"pcm")
        c.resume()
        c.speak(b"carol", b"pcm", Mock(title="クリスマス", command=b"S"))
        c.resume()
        c.speak(wav, b"pcm", song)
        self.assertEqual([value for key, value in c.events.queue if key == "performance_wav"], [wav])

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
