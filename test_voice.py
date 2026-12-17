"""声やキーボードで渡す日本語の質問を機器なしで試す。"""

import unittest
from unittest.mock import patch

from brain import Brain
from spoken_input import tidy_call


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        request = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = request.start()
        self.addCleanup(request.stop)

    def test_fillers_and_duplicate_calls_do_not_swallow_the_question(self):
        for phrase in ("えっと、サンタもん、今は何度？", "サンタもん、サンタもん、何度？",
                       "あのー、ねえ、さんたもん！サンタモン、何度？"):
            self.assertIn("21度", self.bot.reply(phrase, "チップ温度は21度。"))
        self.request.assert_not_called()
        for text in ("サンタもん、サンタもんって誰？", "「サンタもん、サンタもん、何度？」",
                     "あの、サンタもんの名前じゃない", "サンタもん、歌ってほしくない"):
            self.assertEqual(tidy_call(text), text)

    def test_spoken_sensor_numbers_respect_places_fraction_and_sign(self):
        context = "チップ温度は-3度。明るさは128/255。磁場は1340マイクロテスラ。振られた回数は12回。"
        for phrase, verdict in [
            ("明るさは百二十八以上？", "うん、"),
            ("明るさは五十パーセント以下？", "ううん、"),
            ("今のチップの温度はマイナス三点五度より高い？", "うん、"),
            ("磁場は千三百四十マイクロテスラ以上？", "うん、"),
            ("振った回数は十二回未満？", "ううん、"),
            ("明るさは一二八以下？", "うん、"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(self.bot.reply(phrase, context).startswith(verdict))
        self.request.assert_not_called()
        for text in ("明るさは二十十以上？", "温度は三点二十度以上？", "一昨日は何度？"):
            self.assertEqual(self.bot.reply(text, context), "雑談なのだ。")

    def test_sensor_ranges_handle_both_boundaries_units_and_missing_data(self):
        context = "チップ温度は-3度。明るさは120/255。振られた回数は10回。"
        for phrase, expected in [
            ("明るさが80から120の間？", "範囲内"),
            ("明るさは八十以上百二十未満ですか", "範囲外"),
            ("チップの温度はマイナス三度以上0度以下？", "範囲内"),
            ("振った回数は10回から10回まで？", "範囲内"),
            ("明るさは４０％以上５０％以下？", "範囲内"),
            ("明るさは120以上120未満？", "空っぽ"),
            ("温度は20度から10度の間？", "小さい方"),
            ("温度は20度から30回の間？", "単位"),
            ("磁場は25から80の間？", "測れない"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(expected, self.bot.reply(phrase, context))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("明るさを80から120に変えて", context), "雑談なのだ。")

    def test_change_people_or_quantity_only_in_a_distribution_conversation(self):
        say = self.bot.reply
        self.assertIn("ひとり4枚ずつ", say("クッキーを12枚、3人で分けると？"))
        self.assertIn("2枚ずつ。2枚余る", say("じゃあ、五人なら？"))
        self.assertIn("4枚ずつ。ぴったり", say("20枚だったら？"))
        self.assertIn("0人には", say("0人の場合は？"))
        self.assertIn("2枚ずつ。4枚余る", say("では8人だと？"))
        self.request.assert_not_called()
        self.assertEqual(say("2袋なら？"), "雑談なのだ。")
        self.assertEqual(say("5人なら？"), "雑談なのだ。")
        for event in (self.bot.clear, lambda: say("ありがとう"), lambda: self.bot.remember("質問", "返事")):
            say("プレゼントを20個、4人で分けて")
            event()
            self.assertEqual(say("6人なら？"), "雑談なのだ。")

    def test_music_pitch_queries_detuning_and_out_of_range(self):
        for query, expected in [
            ("440Hzは何の音？", "ラ4"), ("４４２ヘルツはどの音？", "ラ4より約8セント高い"),
            ("438Hzは何の音ですか？", "ラ4より約8セント低い"), ("261.6Hzは何の音？", "ド4"),
            ("ド4は何ヘルツ？", "261.6ヘルツ"), ("ラ四は何Hz？", "440ヘルツ"),
            ("サンタもん、C#4は何ヘルツ？", "277.2ヘルツ"), ("レ♭4は何Hz？", "277.2ヘルツ"),
            ("0Hzは何の音？", "ド0からシ8"), ("シ9は何ヘルツ？", "ド0からシ8"),
        ]:
            with self.subTest(query=query):
                self.assertIn(expected, self.bot.reply(query))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("440Hzはどんな気分になる音？"), "雑談なのだ。")

    def test_music_interval_uses_the_same_pitches_as_frequency_queries(self):
        for query, expected in (
                ("サンタもん、ド4からソ4は何半音？", "7半音上がる"),
                ("ソ四からド四まではなん半音ですか？", "7半音下がる"),
                ("Ｂ３からc4まで何半音？", "1半音上がる"),
                ("C#4からレフラット4は何半音？", "同じ高さ"),
                ("ファシャープ5とファ4の差は何半音かな？", "13半音"),
                ("A4とラ♭4は何半音違うの？", "1半音"),
                ("ド♭0からド4は何半音？", "ド0からシ8"),
                ("シ8とシ♯8は何半音違う？", "ド0からシ8")):
            with self.subTest(query=query):
                self.assertIn(expected, self.bot.reply(query))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("ド4からソ4まで弾ける？"), "雑談なのだ。")
        self.assertEqual(self.bot.reply("ドとソは何半音？"), "雑談なのだ。")

    def test_one_word_answers_depend_on_the_question_actually_asked(self):
        from banter import LINES

        def context(name):
            return f"本体は未接続。直前に自分からこう話しかけた。『{LINES[name]}』きみの返答に合わせて話す。"

        for prompt, word, expected in [
            ("star", "うん", "ツリー"), ("star", "無理", "紙"),
            ("chimney", "うん", "えんとつ"), ("chimney", "ないよ", "ドア"),
            ("gift", "うん", "リボン"), ("gift", "うれしくない", "クッキー"),
            ("snowman", "人参", "うさぎ"), ("snowman", "エビフライ", "しっぽ"),
        ]:
            with self.subTest(prompt=prompt, word=word):
                self.assertIn(expected, self.bot.reply(word, context(prompt)))
        self.request.assert_not_called()
        for word, previous in (("うん", ""), ("エビフライ", context("gift")),
                               ("うん、雪ってどうして白い？", context("star"))):
            self.assertEqual(self.bot.reply(word, previous), "雑談なのだ。")

    def test_links_keep_their_labels_and_code_is_not_a_spoken_turn(self):
        for raw, expected in (
            ("[星の地図](https://example.org/a_(b)?x=12)を見よう！", "星の地図を見よう！"),
            ("星の地図(https://example.org)を見よう！", "星の地図を見よう！"),
            ("星の地図(https://example.org/a_(b))を見よう！", "星の地図を見よう！"),
            ("星の地図[https://example.org]を見よう！", "星の地図を見よう！"),
            ("```print(1)```\n雪なのだ！", "雪なのだ！"),
            ("ほら、~~~隠れた文~~~雪なのだ！", "ほら、雪なのだ！"),
            ("鈴を鳴らすのだ！\nhttps://example.org/p/1/2", "鈴を鳴らすのだ！"),
            ("```python\nprint('ずんだもん')\n```\nきれいな雪なのだ！", "きれいな雪なのだ！"),
            ("星なのだ。\n~~~\nユーザー：コード\n~~~\n探そう！", "星なのだ。探そう！"),
            ("白いよ！\n```js\n途中のコード", "白いよ！"),
        ):
            with self.subTest(raw=raw):
                self.request.return_value = {"message": {"content": raw}}
                self.assertEqual(self.bot.reply("何を見つけた？"), expected)
                self.assertEqual(self.bot._turns[-1][1], expected)
        self.bot.clear()
        for raw in ("```\n歌って\n```", "https://example.org/雪/123"):
            self.request.return_value = {"message": {"content": raw}}
            self.bot.reply("何を見つけた？")
            self.assertTrue(self.bot.last_error)
            self.assertFalse(self.bot._turns)

    def test_tempo_duration_uses_quarter_note_beats_in_both_meter_formats(self):
        for phrase, expected in [
            ("ＢＰＭ１２０の一拍は何秒？", "0.5秒"),
            ("テンポ90の四分音符は何秒？", "約0.667秒"),
            ("120BPMで3/4拍子を8小節演奏すると何秒？", "12秒"),
            ("BPM120で4分の3拍子を8小節弾くと何秒？", "12秒"),
            ("BPM120で6/8拍子の2小節は何秒？", "3秒"),
            ("BPM60で4拍子を8小節なら何秒？", "32秒"),
            ("BPM0の1拍は何秒？", "テンポ"),
            ("BPM90で8小節は何秒？", "何拍子"),
            ("BPM120で3/0拍子の2小節は何秒？", "確かめて"),
            ("BPM120で3/4拍子の0小節は何秒？", "確かめて"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(expected, self.bot.reply(phrase))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("BPM120の歌は何が好き？"), "雑談なのだ。")

    def test_missing_meter_is_supplied_once_before_the_next_topic(self):
        say = self.bot.reply
        for question, answer, expected in (
                ("BPM90で8小節は何秒？", "4拍子", "約21.333秒"),
                ("テンポ120で8小節は何秒？", "拍子は四分の三拍子だよ", "12秒"),
                ("120BPMの2小節は何秒？", "サンタもん、６／８拍子です", "3秒"),
                ("BPM60で4小節は何秒？", "3/0拍子", "確かめて")):
            with self.subTest(question=question):
                prompt = say(question)
                self.assertIn("何拍子", prompt)
                self.assertEqual(say("もう一度言って"), prompt)
                self.assertIn(expected, say(answer))
        self.assertIn("何拍子", say("BPM90で8小節は何秒？"))
        self.assertIn("何拍子", say("BPM60で2小節は何秒？"))
        self.assertIn("8秒", say("四拍子で"))
        self.request.assert_not_called()
        self.assertEqual(say("4拍子"), "雑談なのだ。")
        for end in (self.bot.clear, lambda: say("ありがとう"), lambda: self.bot.remember("歌って", "歌ったよ"),
                    lambda: say("BPM0で2小節は何秒？"), lambda: say("BPM90で0小節は何秒？")):
            say("BPM90で8小節は何秒？")
            end()
            self.assertEqual(say("4拍子"), "雑談なのだ。")

    def test_single_kana_prompts_for_a_word_but_keeps_the_turn(self):
        say = self.bot.reply
        say("しりとり")
        self.assertIn("「た」から始まる2文字以上", say("た"))
        self.assertIn("ごりら", say("タマゴ"))
        self.assertIn("「ら」から始まる2文字以上", say("ラ！"))
        self.assertIn("ぱんだ", say("らっぱ"))
        self.request.assert_not_called()
        say("しりとりをやめて")
        self.assertEqual(say("た"), "雑談なのだ。")

    def test_word_chain_alternates_rejects_repeats_and_finishes(self):
        say = self.bot.reply
        self.assertIn("「た」", say("サンタもん、しりとりしよう！"))
        self.assertIn("惜しい", say("りんご"))
        self.assertIn("ごりら", say("タマゴ"))
        self.assertIn("もう出た", say("たまご"))
        self.assertIn("もう出た", say("ゴリラ"))
        self.assertIn("「ら」", say("次は何から？"))
        self.assertIn("らっぱ", say("ヒント"))
        self.assertIn("ぱんだ", say("ラッパ"))
        self.assertIn("ぼくの勝ち", say("だいこん"))
        self.request.assert_not_called()
        self.assertEqual(say("たまご"), "雑談なのだ。")

    def test_word_chain_undo_removes_both_answers_but_skips_hints_and_rejections(self):
        say = self.bot.reply
        say("しりとりしよう")
        self.assertIn("最初", say("しりとりを一つ戻して"))
        self.assertIn("ごりら", say("タマゴ"))
        self.assertIn("ぱんだ", say("らっぱ"))
        say("ヒント")
        say("らっぱ")
        say("もみのき")
        self.assertIn("「ら」", say("シリトリを１つ戻してね"))
        self.assertIn("もう出た", say("ごりら"))
        self.assertIn("ぱんだ", say("らっぱ"))
        self.assertIn("「ら」", say("しりとりを一手戻して"))
        self.assertIn("「た」", say("しりとりをひとつもどして"))
        self.assertIn("ごりら", say("たまご"))
        say("しりとり")
        self.assertIn("最初", say("しりとりを一つ戻して"))
        self.request.assert_not_called()
        for end in (self.bot.clear, lambda: say("しりとり終了"), lambda: say("らいおん")):
            say("しりとり")
            say("たまご")
            end()
            self.assertEqual(say("しりとりを一つ戻して"), "雑談なのだ。")

    def test_word_chain_handles_vowels_small_kana_interruptions_and_reset(self):
        say = self.bot.reply
        say("シリトリ")
        self.assertIn("あひる", say("タワー"))
        self.assertIn("21度", say("温度は？", "チップ温度は21度。"))
        self.assertIn("「る」", say("しりとりの続き"))
        self.assertIn("ここまで", say("しりとりをやめて"))
        say("しりとりを始めて")
        self.assertIn("やね", say("たいしゃ"))
        self.request.assert_not_called()
        self.bot.clear()
        self.assertEqual(say("ねこ"), "雑談なのだ。")
