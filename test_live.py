"""Live demo controls without a physical USB device."""
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from santa_chat import Chat
from chatter import QUIPS, SONGS
from play_requests import Activities, auto_selection


class MemoryTests(unittest.TestCase):
    @patch("play_requests.random.randint", side_effect=[3, 5, 7, 1, 6, 2])
    def test_growing_sequence_with_spoken_and_typed_answers(self, random_digit):
        a = Activities()
        self.assertIn("3！", a.reply("記憶ゲームを始めて"))
        for n, reply in enumerate(("三", "さん、ご", "３５７", "三五七一", "35716", "357162"), 1):
            self.assertIn(str(n) + "回", a.reply(reply))
        self.assertIsNone(a.reply("357162"))
        self.assertEqual(random_digit.call_count, 6)

    def test_wrong_order_cancel_and_switch_to_other_games(self):
        a = Activities()
        with patch("play_requests.random.randint", side_effect=[2, 4]):
            a.reply("記憶ゲーム")
            a.reply("2")
            self.assertIn("2、4", a.reply("42"))
        self.assertIsNone(a.reply("24"))
        for command in ("ギブアップ", "数当てゲーム", "三択クイズ", "じゃんけんグー", "明るさは？"):
            a.reply("記憶ゲーム")
            a.reply(command)
            self.assertFalse(a.memory)
            a.reply("記憶ゲーム")
            self.assertIsNone(a.secret)
            self.assertIsNone(a.quiz)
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

    def process(self, transcribe=None):
        c = self.chat
        results = []

        def finish(item):
            results.append(item)
            c.stop.set()

        with (patch("santa_chat.Brain") as brain, patch("santa_chat.Thread"),
              patch("santa_chat.engine", return_value=nullcontext("test")),
              patch("hearing.SpeechDetector"), patch("hearing.Hearing") as hearing,
              patch("santa_chat.synthesize", return_value=b"wav") as synth,
              patch("santa_chat.convert_voice", return_value=b"pcm"),
              patch.object(c.answers, "put", side_effect=finish)):
            hearing.return_value.transcribe.side_effect = transcribe
            brain.return_value.reply.return_value = "ようこそ！"
            c.think()
        return results[0], synth, brain.return_value

    def test_captions_skip_synthesis_and_replay_but_keep_song_audio(self):
        c = self.chat
        c.last_spoken = (b"old", b"old")
        self.do("speaker", "captions")
        self.assertIsNone(c.last_spoken)
        c.request("ここはどこ？")
        result, synth, _ = self.process()
        self.assertIn(("santa", "ようこそ！"), list(c.events.queue))
        self.assertEqual(result, (c.turn, None, None, None))
        synth.assert_not_called()
        c.speak(*result[1:])
        self.assertFalse(c.busy)
        c.speak(b"late", b"late")
        c.board.send_voice.assert_not_called()
        c.board.songs = True
        c.speak(b"wav", b"pcm", Mock(title="星", command=b"S"))
        c.board.io.write.assert_called_with(b"S")

    def test_escape_during_transcription_discards_only_the_old_turn(self):
        c = self.chat
        c.request(b"first")
        first = c.turn

        def transcribe(_):
            self.do("cancel_listen")
            self.assertFalse(c.busy)
            c.board.io.write.assert_called_with(b"R")
            c.request(b"second")
            return "取り消した質問"

        result, synth, brain = self.process(transcribe)
        self.assertEqual(result, (first, None, None, None))
        self.assertNotEqual(first, c.turn)
        self.assertTrue(c.busy)
        self.assertEqual(c.recognizing_turn, c.turn)
        self.assertEqual(c.jobs.get_nowait()[1], b"second")
        self.assertNotIn(("user", "取り消した質問"), list(c.events.queue))
        brain.reply.assert_not_called()
        brain.remember.assert_not_called()
        synth.assert_not_called()

    def test_escape_does_not_cancel_a_text_question(self):
        c = self.chat
        c.request("今日は？")
        turn = c.turn
        self.do("cancel_listen")
        self.assertEqual(c.turn, turn)
        self.assertTrue(c.busy)

    def test_only_the_last_waiting_question_is_removed(self):
        c = self.chat
        c.ready.clear()
        for text in ("一", "二", "三"):
            self.do("text", text)
            c.idle()
        self.assertTrue(c.jobs.empty())
        c.ready.set()
        c.idle()
        self.assertEqual(c.jobs.get_nowait()[1], "一")
        self.do("drop_pending")
        self.assertTrue(c.busy)
        self.assertEqual(list(c.pending), ["二"])
        c.resume()
        c.idle()
        self.assertEqual(c.jobs.get_nowait()[1], "二")
        self.do("drop_pending")
        self.assertEqual([n for key, n in c.events.queue if key == "pending"], [1, 2, 3, 2, 1, 0])
        self.do("text", "四")
        self.do("clear")
        self.assertFalse(c.pending)
        self.assertEqual([n for key, n in c.events.queue if key == "pending"][-1], 0)

    def test_auto_selection_preserves_switch_manual_requests_and_rotation(self):
        c = self.chat
        self.do("auto", False)
        c.request("サンタもん、自動おしゃべりを歌だけにして！")
        result, synth, brain = self.process()
        c.speak(*result[1:])
        synth.assert_not_called()
        brain.reply.assert_not_called()
        self.assertFalse(c.auto)
        self.assertEqual([c.rotation.next_clip(c.auto_content) for _ in range(4)], [14, 5, 14, 5])
        self.assertIsNone(auto_selection("歌って"))
        self.assertIsNone(auto_selection("自動おしゃべりを歌だけにしないで"))
        c.speak(None, None, auto_selection("自動おしゃべりは独り言だけにして"))
        self.assertEqual({c.rotation.next_clip(c.auto_content) for _ in QUIPS}, set(QUIPS))
        c.speak(None, None, auto_selection("自動おしゃべりを両方に戻して"))
        self.assertIn([c.rotation.next_clip(c.auto_content) for _ in range(3)][-1], SONGS)
        self.assertFalse(c.auto)

    def test_magnetic_game_requires_working_magnetometer_and_only_rewards_once(self):
        c = self.chat
        c.request("サンタもん、宝探しゲームを始めて！")
        result, synth, _ = self.process()
        synth.assert_not_called()
        self.assertEqual(result[-1], "magnetic_game")
        self.frame.flags &= ~32
        c.speak(*result[1:])
        self.assertIsNone(c.sensor_game)
        self.frame.flags |= 32
        with patch("santa_chat.time.monotonic", return_value=0) as clock:
            c.speak(*result[1:])
            self.assertEqual(c.sensor_game.title, "宝探しゲーム")
            for index, value in enumerate([50] * 4 + [85] * 4):
                clock.return_value = .26 * index
                self.frame.mx = value
                c.update(self.frame)
                c.idle()
        self.assertIsNone(c.sensor_game)
        self.assertIn("歌って", c.jobs.get_nowait()[1])
        self.assertTrue(c.jobs.empty())

    def test_reaction_false_start_ends_game_without_reward(self):
        c = self.chat
        c.request("反応ゲーム")
        result, synth, _ = self.process()
        self.assertEqual(result[-1], "reaction_game")
        synth.assert_not_called()
        with patch("santa_chat.time.monotonic", return_value=0) as clock:
            c.speak(*result[1:])
            for index, value in enumerate([100] * 4 + [10]):
                clock.return_value = .26 * index
                self.frame.light = value
                c.update(self.frame)
                c.idle()
        self.assertTrue(any("フライング" in s for k, s in c.events.queue if k == "info"))
        self.assertIsNone(c.sensor_game)
        self.assertTrue(c.jobs.empty())

    def test_sensitivity_applies_to_onset_with_or_without_model(self):
        p = self.chat.phrases
        for model in (None, Mock()):
            p.detector = model
            if model:
                model.feed.return_value = .35
            for profile, level, expected in ((0, 125, False), (1, 125, True), (2, 200, False)):
                p.reset()
                self.assertEqual(p.sensitivity, profile)
                for _ in range(8):
                    p.feed(receive(wire(level)))
                self.assertEqual(bool(p.words), expected)
                previous = bytes(p.words)
                self.do("sensitivity")
                self.assertEqual(bytes(p.words), previous)
                if model and profile == 1:
                    model.feed.return_value = .20
        self.do("listen")
        lead = bytes(self.chat.manual_audio)
        self.chat.update(self.frame)
        self.do("sensitivity")
        self.assertEqual(self.chat.manual_audio, lead + self.frame.audio)

    def test_pause_settings_preserve_recording_limit(self):
        from play_requests import speech_pause_request

        c, p = self.chat, self.chat.phrases
        self.assertIsNone(speech_pause_request("聞き取りの待ち時間を長くしないで"))
        voice = receive(wire(850))
        for command, frames in (("長くして", 80), ("短めにして", 25), ("元に戻して", 45)):
            c.speak(None, None, speech_pause_request("聞き取りの待ち時間を" + command))
            for _ in range(12):
                p.feed(voice)
            for _ in range(frames - 1):
                self.assertIsNone(p.feed(self.frame))
            self.assertEqual(len(p.feed(self.frame)), 160 * (12 + frames))
        for _ in range(499):
            self.assertIsNone(p.feed(voice))
        self.assertEqual(len(p.feed(voice)), 80000)

    def test_wrapped_frame_counter_and_delayed_pc_keep_contiguous_audio(self):
        from dataclasses import replace
        c = self.chat
        c.update(replace(self.frame, seq=65535))
        self.do("listen")
        with patch("santa_chat.time.monotonic", return_value=c.last_seen + 1):
            c.update(replace(self.frame, seq=0))
        self.assertIsNotNone(c.manual_audio)

    def test_a_long_usb_gap_never_splices_recordings(self):
        from dataclasses import replace
        c, voice = self.chat, receive(wire(810))
        with patch("santa_chat.time.monotonic", return_value=10) as clock:
            for _ in range(8):
                c.update(voice)
            self.assertTrue(c.phrases.words)
            clock.return_value = 10.75
            voice = replace(voice, seq=voice.seq + 38)
            c.update(voice)
            self.assertFalse(c.phrases.words)
            self.assertEqual(len(c.phrases.pre), 1)
            self.do("hold", "begin")
            clock.return_value = 10.87
            c.update(voice)
            self.assertIsNotNone(c.manual_audio)
            clock.return_value = 11.7
            c.update(replace(voice, seq=voice.seq + 42))
            self.assertIsNone(c.manual_audio)
            self.do("hold", "send")
            self.assertTrue(c.jobs.empty())
            self.assertTrue(any("USBの音" in s for k, s in c.events.queue if k == "info"))

    def test_speed_reaches_synth_and_resets_without_changing_the_song(self):
        from play_requests import speed_request

        c = self.chat
        self.assertIsNone(speed_request("速く話してほしくない"))
        self.assertIsNone(speed_request("ゆっくり歌って"))
        for command, speed in (("ゆっくり話して", .88), ("早口で話して", 1.3),
                               ("話す速さを元に戻して", 1.09)):
            c.speak(None, None, speed_request(command))
            self.assertEqual(c.reply_speed, speed)
        c.speak(None, None, speed_request("サンタもん、もう少しゆっくりしゃべって"))
        c.request("こんにちは")
        result, synth, _ = self.process()
        self.assertEqual(synth.call_args.args[-1], .88)
        self.assertEqual(result[1], b"wav")

    def test_count_only_finished_automatic_clips(self):
        from dataclasses import replace
        from play_requests import auto_count_request

        c = self.chat
        self.do("auto", False)
        c.speak(None, None, auto_count_request("自動おしゃべりを21回だけして"))
        self.assertFalse(c.auto)
        self.assertIsNone(auto_count_request("自動おしゃべりを2回だけしないで"))
        c.speak(None, None, auto_count_request("自動おしゃべりを二回だけして"))
        self.assertTrue(c.auto)
        for flags, done, new_count in ((133, 4, 2), (5, 5, 2), (133, 6, 1), (133, 7, None)):
            c.update(replace(c.frame, flags=flags))
            c.update(replace(c.frame, flags=97, done=done))
            c.update(replace(c.frame))
            self.assertEqual(c.auto_remaining, new_count)
        self.assertFalse(c.auto)
        self.assertIn(("auto", False), list(c.events.queue))
        c.speak(None, None, auto_count_request("自動おしゃべりを三回だけ"))
        self.assertIn("3回", c.chatter_status())
        self.do("auto", True)
        self.assertIsNone(c.auto_remaining)

    def test_which_song_uses_known_catalog_and_previous_automatic_clip(self):
        from carols import Repertoire

        songs = Repertoire()
        self.assertIn("まだ", songs.describe("今の曲は？"))
        listing = songs.describe("サンタもん、どんな歌が歌えるの？")
        for song in SONGS.values():
            self.assertIn(song.title, listing)
        self.assertIsNone(songs.describe("さっきの曲を歌って"))
        self.assertIsNone(songs.last)
        c = self.chat
        c.last_auto = 14
        c.request("さっきの曲のタイトルは？")
        result, synth, brain = self.process()
        self.assertIn(SONGS[14].title, synth.call_args.args[2])
        self.assertIsNone(result[-1])
        brain.reply.assert_not_called()

    def test_lyric_preview_never_plays_audio_or_replaces_encore(self):
        from carols import BELLS, SPARK, Repertoire

        songs = Repertoire()
        self.assertIn("曲名", songs.lyrics_preview("歌詞だけ見せて"))
        songs.choose("ジングルベル")
        self.assertIn(SPARK.lyrics, songs.lyrics_preview("スパークガレージの星の歌詞を表示して"))
        self.assertIn(BELLS.lyrics, songs.lyrics_preview("さっきの歌の歌詞を見せて"))
        self.assertIs(songs.choose("アンコール"), BELLS)
        self.assertIsNone(songs.lyrics_preview("ジングルベルの歌詞は見せないで"))
        c = self.chat
        c.request("サンタもん、ジングルベルの歌詞だけ見せて")
        result, synth, brain = self.process()
        self.assertEqual(result[1:], (None, None, None))
        self.assertTrue(any(BELLS.lyrics in text for key, text in c.events.queue if key == "santa"))
        synth.assert_not_called()
        brain.reply.assert_not_called()

    def test_reaction_stats_exclude_timeouts_and_reset_on_clear(self):
        from live_games import ReactionGame
        from play_requests import asks_reaction_score

        c = self.chat
        self.assertTrue(asks_reaction_score("反応ゲームの記録は？"))
        self.assertIn("まだ", c.reaction_report())
        for lag in (.4, .2, 21):
            g = c.sensor_game = ReactionGame(0)
            g.cue_at, g.reference = 1, 100
            self.frame.light = 10
            c.last_seen = 1 + lag
            c.play_sensor_game(c.last_seen)
            c.resume()
        self.assertEqual(c.jobs.qsize(), 2)
        self.assertIn("2回成功", c.reaction_report())
        self.assertIn("最速は約0.2秒、平均は約0.3秒", c.reaction_report())
        self.do("clear")
        self.assertIn("まだ", c.reaction_report())

    def test_shake_game_continues_during_board_reactions_only(self):
        from dataclasses import replace

        c = self.chat
        c.speak(None, None, "shake_game")
        c.idle()
        c.update(replace(self.frame, flags=5, clip=1, shakes=8))
        c.idle()
        self.assertIsNotNone(c.sensor_game)
        c.update(replace(self.frame, flags=5, clip=5))
        self.assertIsNone(c.sensor_game)

    def test_game_projection_only_emits_changes_and_clears_on_disconnect(self):
        c = self.chat
        with patch("santa_chat.time.monotonic", return_value=10):
            c.speak(None, None, "reaction_game")
            c.update(self.frame)
            for _ in range(10):
                c.idle()
            c.disconnect()
        updates = [v for key, v in c.events.queue if key == "game"]
        self.assertEqual(len(updates), 3)
        self.assertIn("反応ゲーム", updates[1][0])
        self.assertEqual(updates[-1], ("", False))

    def test_review_blocks_command_until_deliberate_send(self):
        c = self.chat
        self.do("toggle_review")
        c.request(b"song request")
        result, synth, brain = self.process(lambda _: "歌って")
        self.assertIn(("review", "歌って"), list(c.events.queue))
        self.assertNotIn(("user", "歌って"), list(c.events.queue))
        self.assertEqual(result, (c.turn, None, None, None))
        brain.reply.assert_not_called()
        brain.remember.assert_not_called()
        synth.assert_not_called()
        self.do("toggle_review")
        self.assertFalse(c.review_audio)

    def test_addressed_only_drops_room_speech_before_logging(self):
        from santa_chat import AddressedAudio
        from play_requests import addressed_text

        self.assertEqual(addressed_text("ねえ、さんたモンさん、歌って！"), "歌って!")
        self.assertIsNone(addressed_text("サンタもんの話をしたよ"))
        self.assertIsNone(addressed_text("これはサンタもん"))
        c = self.chat
        self.do("toggle_name")
        with patch.object(c.phrases, "feed", return_value=b"voice"):
            c.update(self.frame)
        self.assertIsInstance(c.jobs.queue[0][1], AddressedAudio)
        _, synth, brain = self.process(lambda _: "会場の話")
        brain.reply.assert_not_called()
        synth.assert_not_called()
        self.assertFalse(any(k in ("user", "transcript", "santa") for k, _ in c.events.queue))

    def test_manual_recording_works_without_a_name(self):
        c = self.chat
        self.do("toggle_name")
        self.do("listen")
        for _ in range(20):
            c.update(self.frame)
        self.do("listen")
        self.assertIs(type(c.jobs.queue[0][1]), bytes)
        result, _, _ = self.process(lambda _: "ふりふりゲーム")
        self.assertEqual(result[-1], "shake_game")

    def test_reload_coalesces_and_rolls_back_failed_initialization(self):
        from santa_chat import RELOAD_HEARING
        c = self.chat
        old = Mock()
        c.phrases.detector = old
        c.last_spoken = (b"hello", b"pcm")
        self.do("reload_hearing")
        self.do("reload_hearing")
        self.assertFalse(c.ready.is_set())
        self.assertIs(c.jobs.get_nowait()[1], RELOAD_HEARING)
        self.assertTrue(c.jobs.empty())
        with patch("hearing.Hearing", side_effect=OSError("offline")):
            self.assertIs(c.prepare_hearing(old), old)
        self.assertIs(c.phrases.detector, old)
        self.assertTrue(c.can_hear)
        self.assertTrue(c.ready.is_set())
        with patch("hearing.Hearing") as h, patch("hearing.SpeechDetector") as d:
            self.assertIs(c.prepare_hearing(), h.return_value)
            self.assertIs(c.phrases.detector, d.return_value)
        self.assertEqual(c.last_spoken, (b"hello", b"pcm"))
        self.do("listen")
        self.do("reload_hearing")
        self.assertTrue(c.jobs.empty())

    def test_timing_shows_only_completed_stages_on_operator_screen(self):
        c = self.chat
        c.request(b"recording")
        with patch("santa_chat.time.perf_counter", side_effect=[1, 1.2, 1.65, 2]):
            self.process(lambda _: "非公開の質問")
        self.do("timing")
        self.assertIn(("info", "認識 200ms　返事作成 450ms　音声合成・変換 350ms"), list(c.events.queue))
        self.do("clear")
        self.assertIsNone(c.last_timing)

    def test_timing_for_typed_captions(self):
        c = self.chat
        self.do("speaker", "captions")
        c.request("この町の名前は？")
        self.process()
        self.assertIn("文字入力", c.last_timing)
        self.assertIn("字幕", c.last_timing)

    def test_timer_runs_while_busy_and_fires_only_once(self):
        from play_requests import countdown_request

        c = self.chat
        self.assertIsNone(countdown_request("あと何秒？"))
        self.assertIsNone(countdown_request("タイマーを止めないで"))
        with patch("santa_chat.time.monotonic", return_value=10) as tick:
            c.speak(None, None, countdown_request("一分三十秒のタイマーをかけて"))
            self.assertEqual(c.timer_end, 100)
            c.speak(None, None, countdown_request("1分65秒のタイマー"))
            self.assertEqual(c.timer_end, 100)
            c.busy = True
            for now in (60, 60.1, 100, 101):
                tick.return_value = now
                c.idle()
            self.assertIsNone(c.timer_end)
            self.assertEqual([v for k, v in c.events.queue if k == "timer"], ["残り 01:30", "残り 00:40", ""])
            self.assertEqual(sum("タイマー終了" in v for k, v in c.events.queue if k == "info"), 1)
            c.speak(None, None, countdown_request("タイマーを30秒にして"))
            self.assertEqual(c.timer_end, 131)
            c.speak(None, None, countdown_request("タイマーを止めて"))
            self.assertIsNone(c.timer_end)

    def test_selected_song_is_requested_exactly_once(self):
        from carols import BELLS, Repertoire

        c = self.chat
        with patch("santa_chat.time.monotonic", return_value=10) as clock:
            c.speak(None, None, "tilt_selector")
            for x in [0] * 7 + [-600] * 7 + [0] * 8:
                clock.return_value += .1
                self.frame.x = x
                self.frame.z = 800 if x else 1000
                c.update(self.frame)
                c.idle()
        self.assertIs(Repertoire().choose(c.jobs.get_nowait()[1]), BELLS)
        self.assertTrue(c.jobs.empty())

    def test_claps_do_not_get_sent_for_transcription(self):
        c = self.chat
        c.speak(None, None, "clap_game")
        c.resume_at = 0
        with patch.object(c.phrases, "feed") as feed:
            c.update(self.frame)
        feed.assert_not_called()
        self.assertTrue(c.jobs.empty())

    def test_tilt_is_hidden_during_large_acceleration(self):
        from dataclasses import replace

        c = self.chat
        with patch("santa_chat.time.monotonic", return_value=c.last_seen + 1) as clock:
            c.update(replace(self.frame, x=707, y=0, z=707))
            clock.return_value += 1
            c.update(replace(self.frame, x=1700, y=0, z=707))
        readings = [value.get("tilt") for key, value in c.events.queue if key == "board"]
        self.assertEqual(readings[-2:], [45, None])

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
