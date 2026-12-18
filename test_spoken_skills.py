"""会話に入った時点の状態を使い、機器やモデルなしでやりとりを確かめる。"""

from datetime import datetime
import unittest
from unittest.mock import Mock, patch

from brain import Brain


class SpokenSkillTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("予期しないモデル呼び出し"))
        self.ask = self.bot.reply

    def test_distance_to_sensor_target_refreshes_in_either_direction(self):
        self.assertIn("あと20", self.ask("明るさは150まであといくつ？", "明るさは130/255。"))
        self.assertIn("ちょうど", self.ask("今は？", "明るさは150/255。"))
        self.assertIn("12超え", self.ask("もう一度測って", "明るさは162/255。"))
        self.assertIn("あと22度", self.ask("温度は二十度まであと何度", "チップ温度は-2度。"))
        self.assertIn("あと1.5度", self.ask("温度はマイナス三点五度まであと何度", "チップ温度は-5度。"))
        self.assertIn("あと2回", self.ask("振った回数は4回まであと何回", "振られた回数は2回。"))
        self.assertIn("整数", self.ask("振った回数は4.5回まであと何回"))
        self.assertIn("255", self.ask("明るさ256まであといくつ"))
        self.assertIn("単位", self.ask("明るさは20度まであと何度"))
        self.assertIn("測れない", self.ask("磁場は20まであといくつ", "本体は未接続。"))

    def test_change_percentage_uses_saved_light_not_full_scale(self):
        question = "明るさは何パーセント減った？"
        self.assertIn("覚えて", self.ask(question, "明るさは50/255。"))
        self.ask("明るさを覚えて", "明るさは0/255。")
        self.assertIn("もう一度", self.ask(question, "明るさは100/255。"))
        self.ask("明るさを覚えて", "明るさは60/255。")
        self.assertIn("16.7%減った", self.ask(question, "明るさは50/255。"))
        self.assertIn("測れない", self.ask(question, "本体は未接続。"))
        self.assertIn("150%増えた", self.ask(question, "明るさは150/255。"))
        self.assertIn("同じ", self.ask("明るさは何%増えた", "明るさは60/255。"))
        self.assertIn("100%減った", self.ask("明るさは何%変わった", "明るさは0/255。"))
        self.bot.clear()
        self.assertIn("覚えて", self.ask(question, "明るさは0/255。"))

    def test_spread_uses_only_retained_samples_and_tracks_undo(self):
        self.assertIn("メモして", self.ask("明るさのばらつき"))
        self.ask("温度をメモして", "チップ温度は-1度。")
        self.assertIn("あと一回", self.ask("温度の標準偏差は？"))
        self.ask("温度をメモして", "チップ温度は2度。")
        self.assertIn("母標準偏差は1.5度", self.ask("温度の標準偏差は？"))
        for value in (245, 4, 4, 4, 4, 9):
            self.ask("明るさをメモして", f"明るさは{value}/255。")
        self.assertIn("直近5回の母標準偏差は2", self.ask("明るさのばらつき"))
        self.ask("明るさの直近のメモを消して")
        self.assertIn("直近4回の母標準偏差は0", self.ask("明るさの標準偏差を教えて"))
        self.assertIn("1.5度", self.ask("温度のばらつき"))

    def test_shakes_choose_only_after_arming_for_the_current_scene(self):
        opening = self.ask("クリスマスの物語")
        self.assertIn("一番か二番", self.ask("振って選ぶ"))
        self.assertIn("1回", self.ask("振って選ぶ", "振られた回数は5回。"))
        self.assertIn("まだ", self.ask("決めて", "振られた回数は5回。"))
        self.assertIn("森の奥", self.ask("決めて", "振られた回数は6回。"))
        self.assertIsNone(self.bot._story.reply("決めて", "振られた回数は7回。"))
        self.ask("振って選ぶ", "振られた回数は6回。")
        self.assertIn("ハモった", self.ask("決めて", "振られた回数は8回。"))
        self.ask("物語を一つ戻して")
        self.ask("振って選ぶ", "振られた回数は8回。")
        self.assertEqual(opening, self.ask("物語を一つ戻して"))
        self.assertIsNone(self.bot._story.reply("決めて", "振られた回数は9回。"))
        self.ask("振って選ぶ", "振られた回数は0回。")
        self.assertIn("屋根の先", self.ask("屋根"))
        self.assertIsNone(self.bot._story.reply("決めて", "振られた回数は1回。"))

    def test_missing_wrapped_or_excess_shakes_do_not_choose_a_path(self):
        opening = self.ask("選べる物語")
        for start, end in [(255, 0), (1, 4), (5, None)]:
            self.ask("振って選ぶ", f"振られた回数は{start}回。")
            self.ask("決めて", f"振られた回数は{end}回。")
            self.assertEqual(opening, self.ask("お話の続き"))
            self.assertIsNone(self.bot._story.reply("決めて", "振られた回数は2回。"))

    def test_kanji_word_chain_shares_readings_with_kana_only_when_playing(self):
        self.assertIsNone(self.bot._word_chain.reply("卵"))
        self.ask("しりとり")
        self.assertIn("ごりら", self.ask("卵！"))
        for word in ("たまご", "玉子", "タマゴ"):
            self.assertIn("もう出た", self.ask(word))
        self.assertIsNone(self.bot._word_chain.reply("卵は好き"))
        self.ask("しりとりを一つ戻して")
        self.assertIn("ごりら", self.ask("玉子"))
        self.assertIn("ぱんだ", self.ask("喇叭"))
        self.assertIn("ぼくの勝ち", self.ask("大根"))
        self.assertIsNone(self.bot._word_chain.reply("卵"))

    def test_wishes_removed_only_on_explicit_valid_number_request(self):
        for item in ("そり", "靴下", "ベル"):
            self.ask(f"欲しいものリストに{item}を追加して")
        for n in (0, 4):
            self.assertIn("まだ何も", self.ask(f"プレゼントリストの{n}番を削除して"))
        self.bot._request.side_effect = None
        self.bot._request.return_value = {"message": {"content": "相談なのだ。"}}
        for phrase in ("二番目を消して", "プレゼントリストの2番を消さないで", "プレゼントリストの2番を外してもいい"):
            self.assertEqual(self.ask(phrase), "相談なのだ。")
        self.assertIn("2番目の靴下", self.ask("欲しいものリストの二番目を消して"))
        self.assertIn("そり、ベル", self.ask("プレゼントリストは？"))
        self.assertIn("ベル", self.ask("プレゼントリストの２番を外してね"))
        self.assertIn("そり", self.ask("プレゼントリストの一番を削除してください"))
        self.assertIn("空っぽ", self.ask("プレゼントリストは？"))

    def test_count_presents_needed_and_compare_to_available_stock(self):
        self.assertIn("12枚必要だよ。あと2枚", self.ask("クッキーが10枚で4人に3枚ずつ足りる？"))
        self.assertIn("ぴったり", self.ask("八つの飴を四人に二個ずつ配って足りるかな"))
        self.assertIn("3袋余る", self.ask("お菓子が九袋あるけど3人に一人2袋ずつ足りますか"))
        self.assertIn("同じ単位", self.ask("プレゼント3箱で4人に3個ずつ足りる"))
        self.assertIn("同じ単位", self.ask("飴3個で4人に3個ずつ何枚足りない"))
        self.assertIn("1以上", self.ask("10個で0人に4個ずつ足りる"))
        self.assertIn("1以上", self.ask("10個で1人に0個ずつ足りる"))
        self.assertIn("ひとり3枚", self.ask("クッキーを10枚3人で分けたら"))

    @patch("santa_skills.datetime")
    def test_time_after_counts_whole_days_and_minutes_without_starting_a_timer(self, clock):
        clock.now.return_value = datetime(2026, 12, 31, 22, 40)
        self.assertIn("明日の0時ちょうど", self.ask("今から一時間二十分後は何時？"))
        self.assertIn("明日の0時10分", self.ask("１時間半後って何時"))
        self.assertEqual("23時10分なのだ！", self.ask("三十分後は何時ですか"))
        self.assertIn("あさっての0時40分", self.ask("26時間後は何時何分"))
        self.assertIn("3日後の22時40分", self.ask("72時間後は何時"))
        self.assertIn("あと20分", self.ask("23時まであと何分"))
        self.bot._request.side_effect = None
        self.bot._request.return_value = {"message": {"content": "相談なのだ。"}}
        for word in ("タイマーを３分にして", "今から後は何時", "半後は何時"):
            self.assertEqual("相談なのだ。", self.ask(word))

    def test_spoken_tempo_and_bar_counts_share_kanji_number_rules(self):
        self.assertIn("何拍子", self.ask("テンポ百二十で十六小節は何秒？"))
        self.assertIn("24秒", self.ask("四分の三拍子です"))
        self.assertIn("12秒", self.ask("テンポ百二十で十六分の三拍子を三十二小節弾くと何秒"))
        self.assertIn("2000秒", self.ask("百二十BPMで四拍子の千小節だと何秒"))
        self.assertIn("テンポ", self.ask("テンポ千で一拍は何秒"))
        self.assertIn("0.5秒", self.ask("BPM一二〇で一拍は何秒"))
        self.bot._request.side_effect = None
        self.bot._request.return_value = {"message": {"content": "相談なのだ。"}}
        invalid = "テンポ十百で一拍は何秒"
        self.assertEqual(self.ask(invalid), "相談なのだ。")
        self.assertEqual(self.bot._turns[-1][0], invalid)

    def test_note_durations_use_rational_modifiers_then_round_once(self):
        for phrase, result in [
            ("BPM120で付点八分音符は何秒", "0.375秒"),
            ("BPM120で八分音符は何秒", "0.25秒"),
            ("BPM120で付点十六分音符は何秒", "約0.188秒"),
            ("テンポ60で八分音符の三連符の一音は何秒", "約0.333秒"),
            ("テンポ120の四分音符の3連符ひとつは何秒", "約0.333秒"),
            ("60BPMで全音符なら何秒", "4秒"),
            ("テンポ九十で付点四分音符は何秒", "、1秒"),
            ("BPM120で三分音符は何秒", "確かめて"),
            ("BPM0で付点二分音符は何秒", "テンポ"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(result, self.ask(phrase))

    def test_voice_transposition_carries_octaves_and_checks_both_ends(self):
        for phrase, result in [
            ("ド4を3半音下げると何の音", "ラ3"),
            ("B4を半音上げると何の音？", "ド5"),
            ("シ♭四を十二半音だけ上げたらどの音", "ラ♯5"),
            ("ファシャープ5を二半音下げたら何になる", "ミ5"),
            ("ド0を半音下げたら何の音", "ド0からシ8"),
            ("ド♭0を半音上げると何の音", "ド0からシ8"),
            ("シ8を半音上げると何の音", "ド0からシ8"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(result, self.ask(phrase))

    def test_tuning_against_a_specific_note_does_not_round_to_a_neighbor(self):
        for phrase, result in [
            ("442ヘルツはラ4から何セントずれてる", "ラ4より約8セント高い"),
            ("四百三十八ヘルツはラ四と何セント違う", "約8セント低い"),
            ("220HzはA4と何セント違いますか", "1200セント低い"),
            ("466.164ヘルツはラ4から何セント", "100セント高い"),
            ("466.164Hzはシ♭4から何セント", "ほぼ同じ"),
            ("440Hzはシ♯8から何セント", "ド0からシ8"),
            ("0Hzはド4から何セント", "0より大きい"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(result, self.ask(phrase))

    def test_recall_is_read_only_for_history_and_pending_sensor_context(self):
        self.assertIn("残っていない", self.ask("二つ前に何て聞いた？"))
        first = self.ask("おはよう")
        second = self.ask("サンタもん、名前は？")
        last = self.ask("温度は？", "チップ温度は2度。")
        before = tuple(self.bot._turns)
        self.assertIn("サンタもん、名前は？", self.ask("二つ前に何て聞いた？"))
        self.assertIn("おはよう", self.ask("３つ前の質問を教えて"))
        self.assertEqual(first, self.ask("三つ前の返事を教えて"))
        self.assertEqual(second, self.ask("ふたつ前の答えを読んで"))
        self.assertEqual(last, self.ask("もう一度言って"))
        self.assertEqual(before, tuple(self.bot._turns))
        self.assertIn("3度", self.ask("今は？", "チップ温度は3度。"))
        self.bot.clear()
        self.assertIn("残っていない", self.ask("2回前の返事は"))

    def test_recall_names_the_actual_song_and_limits_long_quotes(self):
        self.bot.remember("雪だるま" * 20, "そうなのだ。")
        self.bot.remember("歌って", "「ジングルベル」を歌ったのだ！")
        self.bot.remember("次の曲", "「スパークガレージの星」を歌ったのだ！")
        self.assertIn("ジングルベル", self.ask("2つ前の返事を聞かせて"))
        self.assertNotIn("アンコール", self.ask("二つ前の返事は？"))
        answer = self.ask("みっつ前の質問を読んでね")
        self.assertIn("最初の部分", answer)
        self.assertLessEqual(len(answer), 40)
