"""Local dialogue skills exercised through the application's conversation brain."""
import unittest
from unittest.mock import Mock, patch

from brain import Brain


class ConversationSkills(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def test_condition_count_is_scoped_to_retained_measurements(self):
        query = "明るさのメモで百未満は何回？"
        self.assertIn("まだない", self.ask(query))
        for n in (1, 99, 100, 101, 100, 0):
            self.ask("明るさをメモして", f"明るさは{n}/255。")
        self.assertIn("5回のうち、当てはまるのは2回", self.ask(query))
        self.assertIn("のは4回", self.ask("明るさの測定メモのうち100以下は何回？"))
        self.ask("明るさの最後のメモを消して")
        self.assertIn("のは1回", self.ask(query))
        self.ask("温度をメモして", "チップ温度は-5度。")
        self.assertIn("のは1回", self.ask("温度のメモでマイナス五度以上は何回？"))
        self.assertIn("のように", self.ask("温度のメモで1回以上は何回？"))
        self.assertIn("のは0回", self.ask("温度のメモで0度以上は何回？"))

    def test_compare_average_on_follow_up_without_recording_new_values(self):
        query = "今の磁場はメモの平均と比べてどう？"
        self.assertIn("まだない", self.ask(query))
        for n in (30, 34, 35):
            self.ask("磁場をメモして", f"磁場は{n}マイクロテスラ。")
        self.assertIn("測れない", self.ask(query))
        self.assertIn("約3マイクロテスラ下", self.ask("今は？", "磁場は30マイクロテスラ。"))
        self.assertIn("約7マイクロテスラ上", self.ask("今は？", "磁場は40マイクロテスラ。"))
        self.assertIn("平均と同じ", self.ask("いまは", "磁場は33マイクロテスラ。"))
        self.assertIn("3回の平均は33", self.ask("磁場の平均"))
        for n in (-1, 0):
            self.ask("温度をメモして", f"チップ温度は{n}度。")
        self.assertIn("約0.5度上", self.ask("温度はメモの平均との差は？", "チップ温度は0度。"))

    @patch("santa_skills.random.randint", return_value=2)
    def test_gift_box_shakes_are_relative_and_single_use(self, target):
        start = "プレゼントの箱を開けたい"
        check = "箱を開けて"
        count = "振られた回数は8回。"
        self.assertIn("つないで", self.ask(start))
        self.assertIn("2回", self.ask(start, count))
        self.assertIn("あと1回", self.ask(check, "振られた回数は9回。"))
        self.assertIn("箱の中身", self.ask(check, "振られた回数は10回。"))
        self.assertIn("先に", self.ask(check, "振られた回数は10回。"))
        for context, result in [("振られた回数は11回。", "1回多かった"),
                                ("振られた回数は0回。", "最初から"), ("未接続", "最初から")]:
            self.ask(start, count)
            self.assertIn(result, self.ask(check, context))
            self.assertIn("先に", self.ask(check, count))
        self.ask(start, count)
        self.bot.clear()
        self.assertIn("先に", self.ask(check, count))
        target.assert_called_with(1, 3)

    def test_three_character_chain_restricts_both_sides_and_hints(self):
        self.assertIn("3文字", self.ask("三文字しりとりを始めて"))
        self.assertIn("3文字", self.ask("竹"))
        self.assertIn("ごりら", self.ask("卵"))
        self.assertIn("らっぱ", self.ask("ヒント"))
        self.ask("しりとりを一手戻して")
        self.assertIn("3文字", self.ask("タコ"))
        self.assertIn("ごりら", self.ask("たまご"))
        self.assertIn("ぱんだ", self.ask("らっぱ"))
        self.ask("しりとり")
        self.assertIn("けいと", self.ask("竹"))
        self.ask("3文字のしりとり")
        self.ask("しりとりをりんごから始めて")
        self.assertNotIn("3文字", self.ask("ごま"))

    def test_shake_to_select_a_wish_cancels_on_edit_or_missing_counter(self):
        prepare, choose = "プレゼントを振って選ぶ", "プレゼントを決めて"
        start = "振られた回数は10回。"
        self.assertIn("二つ以上", self.ask(prepare, start))
        for item in ("絵本", "そり", "鈴"):
            self.ask(f"欲しいものリストに{item}を追加して")
        self.assertIn("本体", self.ask(prepare))
        self.ask(prepare, start)
        self.assertIn("まだ", self.ask(choose, start))
        self.ask("欲しいものリストは？")
        self.assertIn("2番のそり", self.ask(choose, "振られた回数は15回。"))
        self.assertIn("先に", self.ask(choose, start))
        self.ask(prepare, start)
        self.ask("欲しいものリストの変更を取り消して")
        self.assertIn("先に", self.ask(choose, start))
        self.assertEqual(self.bot._wishes.items, ["絵本", "そり"])
        for lost in ("未接続", "振られた回数は9回。"):
            self.ask(prepare, start)
            self.assertIn("選び直して", self.ask(choose, lost))
            self.assertIn("先に", self.ask(choose, start))
        self.ask(prepare, start)
        self.ask("欲しいものリストを消して")
        self.assertIn("先に", self.ask(choose, start))

    def test_distribute_by_portion(self):
        reply = self.ask("クッキー23枚を一人4枚ずつ何人に配れる？")
        self.assertIn("5人分", reply)
        self.assertIn("3枚余る", reply)
        self.assertIn("ぴったり", self.ask("チョコが十二個でひとり三つずつなら何人分？"))
        self.assertIn("0人分", self.ask("二袋の飴を一人三袋ずつで何人分？"))
        self.assertIn("同じ単位", self.ask("チョコ20個を一人3枚ずつ何人に配れる？"))
        self.assertIn("1以上", self.ask("飴3個を一人0個ずつ何人に配れる？"))

    def test_beat_rate_and_period(self):
        query = "440ヘルツと442ヘルツのうなりは？"
        self.assertIn("毎秒2回、周期は0.5秒", self.ask(query))
        self.assertIn("周期は約0.333秒", self.ask("443Hzと440Hzのうなりの周期は何秒？"))
        self.assertIn("毎秒0.5回、周期は2秒", self.ask("四百四十点五ヘルツと四百四十ヘルツのうなりを教えて"))
        self.assertIn("うなりはない", self.ask("440.1Hzと440.100Hzのうなりは"))
        self.assertIn("0より大きい", self.ask("0ヘルツと440Hzのうなりは"))
        self.assertIn("0.0001秒", self.ask("10001Hzと1Hzのうなりは"))

    def test_scale_uses_score_names_and_stays_within_supported_octaves(self):
        self.assertIn("ド4、レ4、ミ4、ファ4、ソ4、ラ4、シ4、ド5", self.ask("ド4からの長音階を教えて"))
        self.assertIn("ラ3、シ3、ド4、レ4、ミ4、ファ4、ソ4、ラ4", self.ask("ラ三からの自然短音階は？"))
        self.assertIn("ソ4、ラ4、シ4、ド5、レ5、ミ5、ファ♯5、ソ5", self.ask("Ｇ４のメジャースケールを読んで"))
        self.assertIn("ラ♯3、ド4", self.ask("シフラット3の長音階は"))
        self.assertIn("シ8なのだ", self.ask("シ7の長音階"))
        for question in ("ド8の長音階", "シ♯7の自然短音階", "ド♭0の長音階"):
            self.assertIn("ド0からシ7", self.ask(question))

    def test_notes_per_measure_uses_exact_duration_and_remainder(self):
        self.assertIn("6個ぴったり", self.ask("四分の三拍子の1小節に八分音符は何個？"))
        self.assertIn("2個入って、四分音符1個分", self.ask("4/4拍子の1小節に付点四分音符は何個？"))
        self.assertIn("9個ぴったり", self.ask("八分の六拍子の一小節に八分音符の三連符の一音は何個？"))
        self.assertIn("5個入って、四分音符4分の1個分", self.ask("4拍子の1小節に付点八分音符は何個？"))
        self.assertIn("0個入って、四分音符3個分", self.ask("3拍子の1小節には全音符がいくつ入る？"))
        self.assertIn("確かめて", self.ask("0/4拍子の1小節に八分音符は何個？"))
        self.assertIn("確かめて", self.ask("3拍子の1小節に三分音符は何個？"))

    def test_calibrated_shade(self):
        query = "影は何パーセント？"
        self.assertIn("測れない", self.ask(query))
        self.ask("明るい方を覚えて", "明るさは180/255。")
        self.assertIn("両方", self.ask(query, "明るさは50/255。"))
        self.ask("暗い方を覚えて", "明るさは170/255。")
        self.assertIn("明暗の差", self.ask(query, "明るさは170/255。"))
        self.ask("暗い方を覚えて", "明るさは20/255。")
        self.ask("明るさを覚えて", "明るさは150/255。")
        self.ask("明るい方を覚えて", "未接続")
        for level, percent in [(240, 0), (180, 0), (100, 50), (60, 75), (0, 100)]:
            self.assertIn(f"約{percent}パーセント", self.ask(query, f"明るさは{level}/255。"))
        self.bot.clear()
        self.assertIn("両方", self.ask(query, "明るさは50/255。"))
