"""Serial framing and speech segmentation without opening a real serial port."""

import io
from pathlib import Path
import unittest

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
        for f in [loud]*18 + [quiet]*32:
            chat.update(f)
        self.assertTrue(chat.busy)
        turn, data, context, previous = chat.jobs.get_nowait()
        self.assertEqual(previous, FIRST_QUIP)
        self.assertTrue(chat.board.io.getvalue().endswith(b"T"))
        self.assertEqual(len(data), 50*160)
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
        for f in [loud]*17 + [quiet]*31:
            self.assertIsNone(gate.feed(f))
        self.assertGreater(len(gate.feed(quiet)), 160 * 49)
        self.assertFalse(gate.words)

    def test_pcm_alignment(self):
        pcm = convert_voice(Path(__file__).with_name("voices").joinpath("hello.wav").read_bytes())
        self.assertEqual(len(pcm) % 1024, 0)
        self.assertTrue(29000 < len(pcm) < 33000)
        self.assertEqual((pcm[0], pcm[-1]), (0, 0))


if __name__ == "__main__":
    unittest.main()
