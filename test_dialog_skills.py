"""Local conversation skills, without Ollama or an actual microphone."""
import unittest
from unittest.mock import Mock

from brain import Brain


class DialogueSkills(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def test_check_both_thresholds_in_one_snapshot(self):
        key = "明るさは百以上かつ温度は三十度未満？"
        reply = self.ask(key, "明るさは100/255。チップ温度は30度。")
        self.assertIn("明るさは100で合格", reply)
        self.assertIn("30度で条件外", reply)
        self.assertEqual(2, self.ask("今は？", "明るさは100/255。チップ温度は29度。").count("合格"))
        self.assertIn("測れない", self.ask("今は？", "明るさは100/255。"))
        self.bot._request.side_effect = None
        self.bot._request.return_value = {"message": {"content": "自由会話なのだ。"}}
        self.assertIn("自由会話", self.ask("温度は10回以上かつ明るさ100以上"))

    def test_pair_sample_is_atomic(self):
        pair = "明るさと磁場をメモして"
        context = "明るさは0/255。磁場は40マイクロテスラ。"
        self.assertIn("どちらも", self.ask(pair, "明るさは128/255。"))
        self.assertIn("違う", self.ask("地磁気と磁場をメモして", context))
        self.assertFalse(self.bot._samples)
        self.assertIn("明るさは0", self.ask(pair, context))
        self.assertIn("回数", self.ask("明るさと振った回数をメモして", context))
        self.assertIn("1回の平均は0", self.ask("明るさの平均"))
        self.assertIn("1回の平均は40", self.ask("地磁気の平均"))
        for level in range(1, 7):
            self.ask(pair, f"明るさは{level}/255。磁場は30マイクロテスラ。")
        self.assertIn("5回の平均は4", self.ask("明るさの平均"))
        self.assertIn("5回の平均は30", self.ask("磁場の平均"))

    def test_trend_uses_the_retained_readings_in_order(self):
        key = "温度の傾向は？"
        self.assertIn("測定を始めて", self.ask(key))
        for n in (0, 1):
            self.ask("温度をメモして", f"チップ温度は{n}度。")
        self.assertIn("あと1回", self.ask(key))
        self.ask("温度をメモして", "チップ温度は0度。")
        self.assertIn("傾向がない", self.ask(key))
        self.ask("温度をメモして", "チップ温度は3度。")
        self.assertIn("0.8度増える", self.ask(key))
        self.ask("温度の最後のメモを消して")
        self.assertIn("傾向がない", self.ask(key))
        for n in range(5):
            self.ask("温度をメモして", f"チップ温度は{-n}度。")
        self.assertIn("1度減る", self.ask("チップ温度の変化の傾向を教えて"))

    def test_magnetic_story_choice_uses_the_change_since_arming(self):
        def field(n):
            return f"磁場は{n}マイクロテスラ。振られた回数は1回。"

        self.ask("クリスマスの物語")
        self.assertIn("測れない", self.ask("磁場で選ぶ"))
        self.ask("振って選ぶ", field(1))
        self.ask("磁場で選ぶ", field(30))
        self.assertIn("屋根の先", self.ask("決めて", field(10)))
        self.ask("磁場で選ぶ", field(10))
        self.assertIn("ひとっ飛び", self.ask("決めて", field(29)))
        self.ask("物語を一つ戻して")
        self.ask("磁場で選ぶ", field(0))
        self.ask("振って選ぶ", field(1))
        self.assertIn("まだ増えて", self.ask("決めて", field(50)))
        self.ask("磁場で選ぶ", field(0))
        self.assertIn("磁場がわからない", self.ask("決めて"))
        self.assertEqual(self.bot._story.scene, "roof")
        self.ask("磁場で選ぶ", field(5))
        self.ask("物語を一つ戻して")
        self.assertIsNone(self.bot._story.reply("決めて", field(40)))

    def test_wish_undo_ignores_reads_and_unsuccessful_edits(self):
        prefix = "欲しいものリスト"
        undo = prefix + "の変更を取り消して"
        self.ask(prefix + "に鈴を追加して")
        self.assertIn("空っぽ", self.ask(undo))
        self.ask(prefix + "に靴を追加して")
        self.ask(prefix + "に本を追加して")
        self.ask(prefix + "の1番と2番を入れ替えて")
        self.assertIn("本、靴", self.ask(prefix))
        self.assertIn("もう", self.ask(prefix + "に本を追加して"))
        self.assertIn("靴、本", self.ask(undo))
        self.assertIn("まだない", self.ask(undo))
        self.ask(prefix + "を全部消して")
        self.assertIn("靴、本", self.ask(undo))
        self.ask(prefix + "の一番を消して")
        self.bot.clear()
        self.assertIn("まだない", self.ask(undo))

    def test_treat_pack_count_uses_whole_bags(self):
        value = self.ask("1袋に8個入りで10人に3個ずつ配るには何袋？")
        self.assertIn("4袋", value)
        self.assertIn("2個余る", value)
        self.assertIn("ぴったり", self.ask("クッキーは一袋五枚入りで十人に一枚ずつ配るなら何袋必要？"))
        self.assertIn("1袋", self.ask("一袋に8本で2人に2本ずつ配るには何袋"))
        self.assertIn("同じ単位", self.ask("一袋に8個で2人に2枚ずつ配るには何袋"))
        for a,b,c in ((0,1,1),(1,0,1),(1,1,0)):
            self.assertIn("1以上", self.ask(f"1袋に{a}個で{b}人に{c}個ずつ配るには何袋"))

    def test_word_game_custom_opening_is_a_used_word(self):
        self.assertIn("次は「ご」", self.ask("しりとりを林檎から始めて"))
        self.assertIn("もう出た", self.ask("りんご"))
        self.assertIn("次は「ぱ」", self.ask("ゴリラ"))
        self.assertIn("文字", self.ask("しりとりをあから始めて"))
        self.assertIn("ん", self.ask("しりとりをキリンから始めて"))
        self.assertIn("「ご」", self.ask("しりとりを一つ戻して"))
        self.assertIn("もう出た", self.ask("リンゴ"))
        self.assertIn("次は「い」", self.ask("しりとりをツリーからはじめて"))
        self.assertIn("次は「た」", self.ask("しりとり"))

    def test_status_reads_local_model_evidence_without_request_or_topic_change(self):
        from unittest.mock import patch
        query = "オラマの状態は？"
        self.assertIn("まだ確認", self.ask(query))
        self.ask("温度は？", "チップ温度は2度。")
        history = tuple(self.bot._turns)
        self.bot._warming = True
        self.assertIn("準備中", self.ask("Ollama動いてる？"))
        self.bot._warming = False
        self.assertEqual(tuple(self.bot._turns), history)
        self.assertIn("3度", self.ask("今は？", "チップ温度は3度。"))
        self.bot._request.assert_not_called()
        with patch("brain.monotonic", return_value=12) as clock:
            self.bot._request.side_effect = TimeoutError()
            self.assertFalse(self.bot.warmup())
            self.assertIn("再試行", self.ask(query))
            clock.return_value = 21
            self.assertIn("次の自由な質問", self.ask(query))
            self.bot._request.assert_called_once()
            self.bot._request.side_effect = None
            self.bot._request.return_value = {"done": True}
            self.assertTrue(self.bot.warmup())
            self.assertIn("前回はオラマから", self.ask(query))
        self.ask("冬の好きな色は？")
        self.assertIn("受け取れなかった", self.ask(query))
        self.bot._request.return_value = {"message": {"content": "白なのだ。"}}
        self.ask("冬の好きな色は？")
        self.assertIn("前回はオラマから", self.ask(query))

    def test_target_bpm_inverts_duration_for_mixed_meters(self):
        for phrase, wanted in [
            ("四分の三拍子で16小節を24秒で弾くには何BPM？", "120BPM"),
            ("6/8拍子の十小節を十五秒で演奏するにはテンポいくつ", "120BPM"),
            ("4拍子で1小節を3.5秒で弾くなら何BPM", "約68.57BPM"),
            ("3/7拍子で4小節を5秒で弾くには何BPM", "拍子"),
            ("4拍子で3小節を0秒で弾くには何BPM", "秒数"),
            ("4拍子で千小節を1秒で弾くには何BPM", "範囲"),
            ("テンポ120で6/8拍子の10小節は何秒", "15秒"),
        ]:
            self.assertIn(wanted, self.ask(phrase))

    def test_midi_note_numbers_cover_entire_protocol_range(self):
        self.assertIn("番号69", self.ask("ラ4のMIDI番号は？"))
        self.assertIn("ド4", self.ask("ミディノート番号六十は何の音"))
        self.assertIn("番号0", self.ask("C-1のMIDI番号は何番"))
        self.assertIn("番号127", self.ask("ソ9のミディ番号を教えて"))
        self.assertIn("0から127", self.ask("MIDI番号128は何の音"))
        self.assertIn("0から127", self.ask("ラ9のミディ番号は？"))
        self.assertIn("番号61", self.ask("レ♭4のMIDI番号は？"))
        for n in range(128):
            name = self.ask(f"MIDI番号{n}は何の音？").split("は")[0]
            self.assertIn(f"番号{n}なのだ", self.ask(f"{name}のMIDI番号は？"))

    def test_major_and_minor_triads_are_classified_by_sounding_bass(self):
        for key, expected in [
            ("ミ4とソ4とド5は何の和音？", "ドを根音にした長三和音、第一転回形"),
            ("ド五とソ三とミ四はどんなコード", "ドを根音にした長三和音、第二転回形"),
            ("C5とA3とE4は何の和音", "ラを根音にした短三和音、基本形"),
            ("レ4とファ4とラ4は何のコード", "短三和音、基本形"),
            ("ド4とミ4とド5は何の和音", "ならない"),
            ("レ4とソ4とラ4は何の和音", "ならない"),
            ("ド0とミ0とソ9は何の和音", "ド0からシ8"),
        ]:
            self.assertIn(expected, self.ask(key))

    def test_spoken_frequency_question_accepts_place_values_and_decimals(self):
        for spoken, digits in [
            ("四百四十", "440"), ("四四二", "442"), ("二百六十一点六三", "261.63"),
            ("二十", "20"), ("零", "0"), ("三千四百五十六", "3456"),
        ]:
            self.assertEqual(self.ask(f"{spoken}ヘルツは何の音？"), self.ask(f"{digits}Hzは何の音？"))
        other = "四百四十ヘルツという言葉を使ったお話を作って"
        self.bot._request.side_effect = None
        self.bot._request.return_value = {"message": {"content": "鈴が鳴ったのだ。"}}
        self.ask(other)
        self.assertEqual(self.bot._request.call_args.args[0][-1]["content"], other)

    def test_shadow_passphrase(self):
        learn = "光の合言葉を覚えて"
        test = "光の合言葉は合ってる？"
        self.ask("明るさを覚えて", "明るさは0/255。")
        self.assertIn("先に", self.ask(test, "明るさは0/255。"))
        self.assertIn("覚えた", self.ask(learn, "明るさは20/255。"))
        self.assertIn("本体", self.ask(learn, "本体は未接続。"))
        self.assertIn("暗く", self.ask(test, "明るさは26/255。"))
        self.assertIn("明るく", self.ask(test, "明るさは12/255。"))
        self.assertIn("正解", self.ask(test, "明るさは15/255。"))
        self.assertIn("20増えた", self.ask("明るさは変わった", "明るさは20/255。"))
        self.bot.clear()
        self.assertIn("先に", self.ask(test, "明るさは20/255。"))
