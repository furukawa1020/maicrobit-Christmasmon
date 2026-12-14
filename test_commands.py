"""Spoken Japanese requests, with no microphone or synthesis engine."""

import random
import unittest
from unittest.mock import patch

from carols import BELLS, SPARK, Repertoire
from chatter import QUIPS, Rotation, mode_request, tune_request


class CommandTests(unittest.TestCase):
    def test_songs_by_lyric(self):
        songs = Repertoire()
        self.assertIs(songs.choose("『そりに乗りこみ』の曲を歌って"), BELLS)
        self.assertIs(songs.choose("サンタもん、僕も飛ぶのだっていう歌を聴かせて"), BELLS)
        self.assertIs(songs.choose("星が降る、の歌をお願い"), SPARK)
        self.assertIs(songs.choose("「ぼくはサンタもん」の曲を歌って"), SPARK)
        self.assertIs(songs.choose("星がふる夜にジングルベルを歌って"), BELLS)
        for text in ("星がふる", "そりに乗りこみ、ってどの曲？", "星の空の歌は歌わないで"):
            self.assertIsNone(songs.choose(text))
            self.assertIs(songs.last, BELLS)

    def test_polite_song_requests(self):
        for request in ("なんか歌ってくれないかな？", "サンタもん、歌ってもらえるかな？",
                        "一曲歌っていただけますか", "ねえ、うたってくださいませんか？"):
            with self.subTest(request=request):
                self.assertIs(Repertoire().choose(request), SPARK)
        self.assertIs(Repertoire().choose("ジングルベルを歌ってくれるかな"), BELLS)
        for text in ("さっき何を歌っていた？", "何を歌ってくれるの？", "歌ってくれないかなって聞いてみた", "歌わないで"):
            self.assertIsNone(Repertoire().choose(text))

    def test_surprise_song_can_be_encored(self):
        songs = Repertoire()
        for request, expected in (("おまかせで一曲", BELLS), ("ランダムに歌って", SPARK),
                                  ("ねえ、サンタもん、曲はお任せ！", BELLS)):
            with patch("carols.random.choice", return_value=expected) as draw:
                self.assertIs(songs.choose(request), expected)
                self.assertIs(songs.choose("アンコール！"), expected)
                draw.assert_called_once_with((SPARK, BELLS))
        self.assertIsNone(songs.choose("おまかせで歌わないで"))
        self.assertIsNone(songs.choose("ランダムって何？"))

    def test_repeat_and_next_are_distinct(self):
        songs = Repertoire()
        self.assertIsNone(songs.choose("もういっかい"))
        for expected in (SPARK, BELLS):
            self.assertIs(songs.choose("もう一曲"), expected)
            for phrase in ("もういっかい歌って", "もういちど", "もっかいお願い",
                           "同じ曲を歌って", "同じ歌を聞かせて", "もう１回お願いします"):
                with self.subTest(song=expected.title, phrase=phrase):
                    self.assertIs(songs.choose(phrase), expected)
        self.assertIs(songs.choose("もう一回、スパークガレージの星を歌って"), SPARK)
        self.assertIsNone(songs.choose("同じ曲を歌わないで"))

    def test_correction_only_selects_an_explicit_replacement(self):
        songs = Repertoire()
        self.assertIs(songs.choose("ジングルベルじゃなくて、スパークガレージの星を歌って"), SPARK)
        self.assertIs(songs.choose("サンタもん、スパークガレージの星ではなくジングルベル"), BELLS)
        for phrase in ("ジングルベルじゃなくて", "ジングルベルではなく違う曲を歌って",
                       "ジングルベルじゃなくて、スパークガレージの星も歌わないで"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(songs.choose(phrase))
                self.assertIs(songs.last, BELLS)

    def test_start_listening_by_ear(self):
        for phrase in ("鼻歌モード開始", "はなうたモードをスタートして", "サンタもん、耳コピして！",
                       "今から歌うから耳コピして", "これからうたうからみみこぴしてみてください"):
            self.assertEqual(tune_request(phrase), "mimic")
        for phrase in ("耳コピって何？", "耳コピしないで", "鼻歌モードは開始した？",
                       "鼻歌モードを開始しないで", "録音開始"):
            self.assertIsNone(tune_request(phrase))

    def test_replay_hummed_melody_before_matching_carols(self):
        for phrase in ("さっきの鼻歌をもう一回歌って", "今のメロディーをもう一度聞かせて",
                       "ねえ、サンタもん、はなうたをもういっかい再生してください"):
            self.assertEqual(tune_request(phrase), "reprise")
        for phrase in ("鼻歌をもう一回歌わないで", "もう一回歌って", "ジングルベルを歌って"):
            self.assertIsNone(tune_request(phrase))
        self.assertEqual(tune_request("鼻歌をまねして"), "mimic")

    def test_questions_and_callouts_leave_room_for_a_reply(self):
        with patch("chatter.random", random.Random(14)):
            rotation = Rotation()
            previous_prompt = False
            for _ in range(12):
                clips = []
                while len(clips) < len(QUIPS):
                    clip = rotation.next_clip()
                    text = QUIPS.get(clip, "")
                    is_prompt = "？" in text or "言ってね" in text
                    self.assertFalse(previous_prompt and is_prompt)
                    previous_prompt = is_prompt
                    if clip in QUIPS:
                        clips.append(clip)
                self.assertCountEqual(clips, QUIPS.keys())

    def test_chatter_switches_require_a_command(self):
        for phrase in ("自動おしゃべりをオフにして", "おしゃべりをOFFにしてください",
                       "ねえ、サンタもん。自動おしゃべり、オフでお願いします"):
            self.assertIs(mode_request(phrase), False)
        for phrase in ("自動おしゃべりをオンにして", "おしゃべりをＯＮにしてくれる？"):
            self.assertIs(mode_request(phrase), True)
        for phrase in ("自動おしゃべりはオン？", "自動おしゃべりOFF?", "自動おしゃべりオフ？",
                       "オンにして", "自動おしゃべりをオフにしないで", "おしゃべりはオンですか"):
            self.assertIsNone(mode_request(phrase))


if __name__ == "__main__":
    unittest.main()
