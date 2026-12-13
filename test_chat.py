"""Serial framing and speech segmentation without opening a real serial port."""

import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from board import Board, FIRST_QUIP, HEADER, MAGIC, convert_voice
from brain import Brain
from carols import BELLS, SPARK, Repertoire
from chatter import QUIPS, SONGS, Rotation, mode_request
from santa_chat import Chat, Phrases
from time import monotonic


class FakeSerial(io.BytesIO):
    in_waiting = 0


def wire(level=110):
    header = HEADER.pack(MAGIC, 123, 97, 16, 110, 22, 0, 7,
                         0, 5, -980, -20, 40, -10, level, 4, 340, 0)
    data = header + bytes([250] * 160)
    return data[:30] + sum(data).to_bytes(2, "little") + data[32:]


def receive(s):
    board = Board.__new__(Board)
    board.io = FakeSerial(s)
    board.songs = True
    board.buffer = bytearray()
    board.heartbeat = lambda: None
    for _ in range(10):
        frame = board.read()
        if frame:
            return frame
    raise AssertionError("no complete frame")


class ChatTests(unittest.TestCase):
    def test_rotation(self):
        rotate = Rotation()
        lines, songs = [], []
        since_song = 0
        last = None
        while len(lines) < 2 * len(QUIPS):
            clip = rotate.next_clip()
            if clip in SONGS:
                songs.append(SONGS[clip])
                self.assertIn(since_song, (2, 3))
                since_song = 0
            else:
                since_song += 1
                self.assertNotEqual(clip, last)
                last = clip
                lines.append(clip)
        self.assertEqual(lines[0], FIRST_QUIP)
        self.assertEqual(set(lines[:len(QUIPS)]), set(QUIPS))
        self.assertEqual(set(lines[len(QUIPS):]), set(QUIPS))
        self.assertEqual(songs[:4], [SPARK, BELLS, SPARK, BELLS])

    def test_voice_controls(self):
        for s in ["サンタもん、静かにして！", "たもん静かにして", "ちょっと黙って", "うるさいよ", "ストップ"]:
            self.assertIs(mode_request(s), False)
        for s in ["また話して", "サンタモン、またしゃべって！", "自動おしゃべりを再開して"]:
            self.assertIs(mode_request(s), True)
        for s in ["静かな歌を歌って", "黙ってないで", "静かにしてって言ったらどうなる？", "もう一曲"]:
            self.assertIsNone(mode_request(s))

    def test_call_response(self):
        question = next(line for line in QUIPS.values() if "メリーって言ったら" in line)
        self.assertIn("大成功", Brain().reply("クリスマス！", question))

    def test_interruption(self):
        chat = Chat()
        chat.board = Board.__new__(Board)
        chat.board.chatter = chat.can_hear = True
        chat.board.port = "TEST"
        chat.board.io = FakeSerial()
        chat.ready.set()
        quiet, loud, playing = receive(wire()), receive(wire(750)), receive(wire(1000))
        playing.clip = FIRST_QUIP
        playing.flags |= 128 | 4
        chat.update(quiet)
        chat.idle()
        self.assertEqual(chat.board.io.getvalue(), bytes([128 + FIRST_QUIP]))
        for _ in range(12):
            chat.update(playing)
        self.assertFalse(chat.phrases.words)
        chat.update(quiet)
        self.assertGreater(chat.auto_at - monotonic(), 3.8)
        chat.resume_at = 0
        for f in [loud]*18 + [quiet]*45:
            chat.update(f)
        self.assertTrue(chat.busy)
        turn, data, context, previous = chat.jobs.get_nowait()
        self.assertEqual(previous, FIRST_QUIP)
        self.assertTrue(chat.board.io.getvalue().endswith(b"T"))
        self.assertEqual(len(data), 63*160)
        chat.resume()
        chat.commands.put(("listen", None))
        chat.controls()
        self.assertTrue(chat.board.io.getvalue().endswith(b"X"))
        self.assertGreater(chat.listen_until - monotonic(), 7.8)
        chat.commands.put(("auto", False))
        chat.controls()
        chat.resume_at = chat.auto_at = 0
        chat.idle()
        self.assertTrue(chat.board.io.getvalue().endswith(b"X"))

    def test_songs(self):
        songs = Repertoire()
        self.assertIs(songs.choose("なんか歌うたって"), SPARK)
        self.assertIs(songs.choose("もう一回！"), SPARK)
        self.assertIs(songs.choose("もう一曲"), BELLS)
        self.assertIs(songs.choose("さんたもん、うたをうたって！"), SPARK)
        self.assertIs(songs.choose("サンタモンの歌"), SPARK)
        self.assertIs(songs.choose("ジングルベルを歌ってください"), BELLS)
        self.assertIs(songs.choose("クリスマスの歌、歌ってもらえませんか"), SPARK)
        for text in ("歌わないで", "歌ってほしくない", "どんな歌が好き？", "誰なの？",
                     "歌ってくれたのは何？", "スパークガレージの星ってどんな曲？"):
            self.assertIsNone(songs.choose(text))

    def test_music_fits_both_speakers(self):
        for song in (SPARK, BELLS):
            data = Path(__file__).with_name("voices").joinpath(song.stem + ".wav").read_bytes()
            pcm = convert_voice(data)
            self.assertEqual(len(pcm) % 1024, 0)
            self.assertTrue(60000 < len(pcm) <= 98304)
            self.assertGreater(max(pcm), 195)

    def test_resync(self):
        bad = wire(500)[:-1] + bytes([2])
        f = receive(b"noise" + bad + wire())
        self.assertEqual((f.level, f.seq, f.mic, f.shakes), (110, 123, True, 7))
        self.assertIn("22度", f.context())

    def test_speech(self):
        gate = Phrases()
        quiet, loud = receive(wire()), receive(wire(800))
        for f in [quiet]*35 + [loud]*3 + [quiet]*45:
            self.assertIsNone(gate.feed(f))
        for f in [loud]*17 + [quiet]*44:
            self.assertIsNone(gate.feed(f))
        self.assertGreater(len(gate.feed(quiet)), 160 * 49)
        self.assertFalse(gate.words)

    def test_soft_voice_and_background(self):
        detector = Mock()
        gate = Phrases(detector)
        quiet, noise = receive(wire(110)), receive(wire(500))
        detector.feed.return_value = .02
        for _ in range(35):
            self.assertIsNone(gate.feed(noise))
        self.assertFalse(gate.words)
        detector.feed.return_value = .65
        for _ in range(13):
            gate.feed(quiet)
        self.assertTrue(gate.words)
        detector.feed.return_value = .02
        for _ in range(45):
            audio = gate.feed(quiet)
        self.assertTrue(audio)
        self.assertFalse(gate.words)
        detector.reset.assert_called()
        detector.feed.return_value = .35
        for _ in range(6):
            gate.feed(quiet)
        self.assertFalse(gate.words)
        for _ in range(6):
            gate.feed(quiet, listening=True)
        self.assertTrue(gate.words)

    def test_one_phrase_across_pause_and_classifier_dropout(self):
        det = Mock()
        gate = Phrases(det)
        strong, quiet = receive(wire(470)), receive(wire())
        det.feed.return_value = .84
        for _ in range(12):
            gate.feed(strong)
        det.feed.return_value = .02
        for f in [quiet]*35 + [strong]*20 + [quiet]*44:
            self.assertIsNone(gate.feed(f))
        self.assertEqual(len(gate.feed(quiet)), 112 * 160)

    def test_loud_phrase_ends_even_when_silero_stays_high(self):
        det = Mock()
        det.feed.return_value = .95
        gate = Phrases(det)
        voice, room, click = receive(wire(800)), receive(wire(150)), receive(wire(310))
        voice.threshold = room.threshold = click.threshold = 565
        for _ in range(30):
            self.assertIsNone(gate.feed(voice))
        for f in [room]*19 + [click] + [room]*24:
            self.assertIsNone(gate.feed(f))
        self.assertEqual(len(gate.feed(room)), 75*160)
        self.assertFalse(gate.words)

    def test_low_confidence_reply_after_auto_question(self):
        chat = Chat()
        chat.board = Mock(port="TEST")
        chat.ready.set()
        chat.can_hear = True
        chat.phrases.detector = Mock()
        chat.phrases.detector.feed.return_value = .11
        playing = receive(wire())
        playing.clip = next(i for i, text in QUIPS.items() if "？" in text)
        playing.flags |= 128 | 4
        chat.update(playing)
        quiet, voice = receive(wire()), receive(wire(350))
        quiet.done += 1
        chat.update(quiet)
        chat.resume_at = 0
        for f in [voice]*20 + [quiet]*45:
            chat.update(f)
        self.assertEqual(chat.jobs.get_nowait()[1], voice.audio*20 + quiet.audio*45)

    def test_button_sends_once_even_if_detector_misses_the_voice(self):
        for mode in ("timeout", "button"):
            with self.subTest(mode=mode):
                chat = Chat()
                chat.ready.set()
                chat.can_hear = True
                chat.board = Mock(port="TEST")
                chat.phrases.feed = Mock(side_effect=AssertionError("automatic gate ran"))
                f = receive(wire())
                chat.frame = f
                chat.commands.put(("listen", None))
                chat.controls()
                for _ in range(50):
                    chat.update(f)
                if mode == "button":
                    chat.commands.put(("listen", None))
                    chat.controls()
                    expected = 50
                else:
                    with patch("santa_chat.time.monotonic", return_value=chat.listen_until+.01):
                        chat.update(f)
                    expected = 51
                self.assertEqual(chat.jobs.get_nowait()[1], f.audio*expected)
                self.assertTrue(chat.jobs.empty())
                self.assertIsNone(chat.manual_audio)
                self.assertTrue(chat.busy)

    def test_listen_during_startup(self):
        for finish in ("ready", "failed", "mute", "clear", "disconnect"):
            with self.subTest(finish=finish):
                chat = Chat()
                chat.board = Mock(port="TEST")
                f = receive(wire())
                chat.update(f)
                chat.start_listen()
                for _ in range(30):
                    chat.update(f)
                    chat.idle()
                chat.start_listen()
                chat.idle()
                self.assertEqual(chat.waiting_audio, f.audio*30)
                self.assertTrue(chat.jobs.empty())
                self.assertFalse(chat.busy)
                chat.board.start_auto.assert_not_called()
                if finish == "mute":
                    f.flags &= ~1
                    chat.update(f)
                elif finish == "clear":
                    chat.commands.put(("clear", None))
                    chat.controls()
                    self.assertIsNone(chat.jobs.get_nowait()[1])
                elif finish == "disconnect":
                    chat.disconnect()
                chat.can_hear = finish != "failed"
                chat.ready.set()
                chat.idle()
                chat.idle()
                self.assertIsNone(chat.waiting_audio)
                if finish == "ready":
                    self.assertEqual(chat.jobs.get_nowait()[1], f.audio*30)
                self.assertTrue(chat.jobs.empty())

    def test_button_does_not_record_during_playback_or_after_mute(self):
        chat = Chat()
        chat.board = Mock(port="TEST")
        chat.ready.set()
        chat.can_hear = True
        playing = receive(wire())
        playing.flags |= 128 | 4
        chat.update(playing)
        chat.commands.put(("listen", None))
        chat.controls()
        chat.update(playing)
        self.assertEqual(chat.manual_audio, b"")
        off = receive(wire())
        off.flags &= ~1
        chat.update(off)
        self.assertIsNone(chat.manual_audio)
        chat.commands.put(("listen", None))
        chat.controls()
        self.assertIsNone(chat.manual_audio)
        self.assertTrue(chat.jobs.empty())

    def test_home_question_correction_is_narrow(self):
        from hearing import _clean
        decoded = SimpleNamespace(no_speech_prob=.04, avg_logprob=-.4,
                                  compression_ratio=1.1, text="ねぇ、さんたも、どこに積んでるの?")
        question = _clean(decoded)
        self.assertEqual(question, "ねぇ、サンタもん、どこに住んでるの?")
        self.assertIn("スパークガレージ", Brain().reply(question))
        decoded.text = "サンタもん、荷物はどこに積んでるの？"
        self.assertEqual(_clean(decoded), decoded.text)
        decoded.text = "え?サンタも自己紹介してください"
        self.assertEqual(_clean(decoded), "サンタもん、自己紹介してください")
        decoded.text = "ねえ、サンタも何回振られた?"
        self.assertEqual(_clean(decoded), "サンタもん、何回振られた?")
        decoded.text = "サンタも来るの？"
        self.assertEqual(_clean(decoded), decoded.text)
        decoded.no_speech_prob = .95
        self.assertEqual(_clean(decoded), "")

    def test_detector_failure_still_allows_voice(self):
        chat = Chat()
        chat.ready.set()
        chat.can_hear = True
        chat.board = Mock(port="TEST")
        chat.phrases.detector = Mock()
        chat.phrases.detector.feed.side_effect = RuntimeError("test")
        chat.update(receive(wire()))
        self.assertIsNone(chat.phrases.detector)
        for f in [receive(wire(610))]*18 + [receive(wire())]*45:
            chat.update(f)
        self.assertTrue(chat.busy)
        self.assertIsInstance(chat.jobs.get_nowait()[1], bytes)

    def test_probe_stops_only_automatic_playback_once(self):
        chat = Chat()
        chat.board = Board.__new__(Board)
        chat.board.chatter = chat.can_hear = True
        chat.board.port = "TEST"
        chat.board.io = FakeSerial()
        chat.ready.set()
        f = receive(wire(210))
        f.clip, f.threshold = FIRST_QUIP, 450
        for flags, level in [(132, 500), (5, 500), (133, 130)]:
            f.flags, f.level = flags, level
            chat.update(f)
        self.assertEqual(chat.board.io.getvalue(), b"")
        f.level = 210
        for _ in range(12):
            chat.update(f)
        self.assertEqual(chat.board.io.getvalue(), b"X")
        self.assertFalse(chat.phrases.words)
        chat.update(receive(wire()))
        self.assertGreater(chat.listen_until, monotonic()+3.8)

    def test_time_to_reply_without_automatic_interruption(self):
        for ask, delay in [(False, 2.5), (True, 4)]:
            chat = Chat()
            chat.board = Mock(port="TEST")
            chat.ready.set()
            chat.can_hear = True
            f = receive(wire())
            f.flags |= 128 | 4
            f.clip = next(i for i, text in QUIPS.items() if ("？" in text) == ask)
            last = receive(wire())
            last.done += 1
            with patch("santa_chat.time.monotonic", return_value=100):
                chat.update(f)
                chat.update(last)
            self.assertEqual(chat.auto_at, 100 + delay)

    def test_pcm_alignment(self):
        pcm = convert_voice(Path(__file__).with_name("voices").joinpath("hello.wav").read_bytes())
        self.assertEqual(len(pcm) % 1024, 0)
        self.assertTrue(29000 < len(pcm) < 33000)
        self.assertEqual((pcm[0], pcm[-1]), (0, 0))


if __name__ == "__main__":
    unittest.main()
