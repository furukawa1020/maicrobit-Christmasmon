"""サンタもんの会話を、実機・モデル・ネットワークなしで試す。"""

from datetime import datetime
import unittest
from unittest.mock import patch

from brain import Brain


class SantaSkillsTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        request = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = request.start()
        self.addCleanup(request.stop)

    @patch("brain.datetime")
    def test_countdown_uses_calendar_days_and_rolls_into_next_year(self, clock):
        for day, phrase, expected in [
            (23, "サンタもん、クリスマスイブまであと何日？", "あと1日"),
            (24, "イヴまで何日？", "今日がクリスマスイブ"),
            (24, "クリスマスまであと何日ですか", "あと1日"),
            (25, "クリスマス当日までなんにち", "今日がクリスマス"),
            (25, "イブまであと何日", "あと365日"),
            (26, "クリスマスまで何日かな", "あと365日"),
        ]:
            with self.subTest(day=day, phrase=phrase):
                clock.now.return_value = datetime(2027, 12, day, 23, 59)
                self.assertIn(expected, self.bot.reply(phrase))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("クリスマスまでに何を作ろう？"), "雑談なのだ。")

    @patch("brain.datetime")
    def test_christmas_weekday_honors_explicit_year_and_next_occurrence(self, clock):
        for day, phrase, year, expected in (
                (24, "クリスマスイブの曜日を教えて", 2027, "12月24日、金曜日"),
                (25, "サンタもん、イブっていつ？", 2028, "12月24日、日曜日"),
                (25, "クリスマス当日は何曜日？", 2027, "12月25日、土曜日"),
                (25, "今年のイブはなんようび？", 2027, "12月24日、金曜日"),
                (23, "来年のクリスマスイヴは何月何日ですか？", 2028, "12月24日、日曜日"),
                (31, "次のクリスマスの日付は？", 2028, "12月25日、月曜日"),
                (31, "今年のクリスマスはいつ？", 2027, "12月25日、土曜日")):
            clock.now.return_value = datetime(2027, 12, day, 23, 59)
            with self.subTest(phrase=phrase):
                answer = self.bot.reply(phrase)
                self.assertIn(f"{year}年", answer)
                self.assertIn(expected, answer)
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("クリスマスはいつから準備する？"), "雑談なのだ。")

    def test_sensor_pairs_follow_question_order_and_keep_unknowns(self):
        context = "チップ温度は-3度。明るさは0/255。磁場は50マイクロテスラ。振られた回数は6回。"
        for phrase, expected in [
            ("温度と明るさは？", "チップ温度は-3度。明るさは0。"),
            ("いまの磁場と振った回数を教えて", "磁場は50マイクロテスラ。振られた回数は6回。"),
            ("今、明るさとチップの温度はどう？", "明るさは0。チップ温度は-3度。"),
        ]:
            self.assertEqual(self.bot.reply(phrase, context), expected)
        self.assertEqual(self.bot.reply("温度と磁力は？", "チップ温度は21度。"),
                         "チップ温度は21度。磁場は測れない。")
        self.assertEqual(self.bot.reply("温度と明るさは？"), "チップ温度は測れない。明るさは測れない。")
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("温度と明るさの関係は？", context), "雑談なのだ。")

    def test_thresholds_respect_boundaries_sign_units_and_missing_values(self):
        context = "チップ温度は-3度。明るさは100/255。振られた回数は4回。"
        for phrase, answer in [
            ("今の明るさは１００以上？", "うん、明るさは100"),
            ("明るさは100以下？", "うん、明るさは100"),
            ("明るさは100未満ですか？", "ううん、明るさは100"),
            ("チップの温度はマイナス3度より高い？", "ううん、チップ温度は-3度"),
            ("温度は-3.5度以上？", "うん、チップ温度は-3度"),
            ("明るさは９９．５以上？", "うん、明るさは100"),
            ("振った回数は4回を超えた？", "ううん、振られた回数は4回"),
            ("磁場は30マイクロテスラ以上？", "今は磁場を測れない"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(self.bot.reply(phrase, context).startswith(answer))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("明るさは90以上にできる？", context), "雑談なのだ。")
        self.assertEqual(self.bot.reply("温度は30回以上？", context), "雑談なのだ。")

    def test_compare_to_explicit_baseline_until_replaced_or_cleared(self):
        before = "チップ温度は-3度。明るさは100/255。"
        after = "チップ温度は2度。明るさは20/255。"
        self.assertIn("先に", self.bot.reply("温度は変わった？", after))
        self.assertIn("100", self.bot.reply("サンタもん、今の明るさを覚えて", before))
        self.assertIn("-3度", self.bot.reply("チップの温度を記録して", before))
        self.assertIn("測れない", self.bot.reply("明るさを覚えて", "本体は未接続。"))
        self.assertIn("80減った", self.bot.reply("明るさはどう変わった？", after))
        self.assertIn("5度増えた", self.bot.reply("温度をさっきと比べて", after))
        self.assertIn("100のまま", self.bot.reply("明るさは変わった？", before))
        self.assertIn("20", self.bot.reply("今の明るさを覚えておいて", after))
        self.assertIn("80増えた", self.bot.reply("明るさはどれだけ変わった？", before))
        self.bot.clear()
        self.assertIn("先に", self.bot.reply("今の明るさは変わった？", before))
        self.request.assert_not_called()

    def test_wishes_are_explicit_ordered_and_local_to_one_conversation(self):
        say = self.bot.reply
        self.assertIn("空っぽ", say("欲しいものリストは？"))
        self.assertIn("入れた", say("サンタもん、ほしいものリストに絵本を追加して"))
        self.assertIn("もうリストにある", say("絵本をプレゼントリストに入れて"))
        self.assertIn("入れた", say("ロボットを欲しい物リストに追加してね"))
        self.assertIn("入れた", say("プレゼントリストにケーキを入れてください"))
        self.assertIn("3つまで", say("欲しいものリストに鈴を追加して"))
        self.assertIn("絵本、ロボット、ケーキ", say("プレゼントのリストを読んで"))
        self.assertIn("外した", say("欲しいものリストからロボットを消して"))
        self.assertIn("入っていない", say("ロボットを欲しいものリストから外して"))
        self.assertIn("絵本、ケーキ", say("ほしいものリストを見せて"))
        self.assertIn("8文字", say("プレゼントリストにとても大きなロボットを追加して"))
        self.assertIn("空にした", say("プレゼントリストを全部消して"))
        self.assertIn("空っぽ", say("プレゼントリストは？"))
        say("欲しいものリストに鈴を追加して")
        self.bot.clear()
        self.assertIn("空っぽ", say("欲しいものリストは？"))
        self.request.assert_not_called()
        self.assertEqual(say("雪が欲しい"), "雑談なのだ。")
        self.assertEqual(say("欲しいものリストに絵本を追加してもいい？"), "雑談なのだ。")

    def test_swap_only_two_existing_wishes_by_number(self):
        say = self.bot.reply
        self.assertIn("まだ何も", say("プレゼントリストの1番と3番を入れ替えて"))
        for item in ("そり", "絵本", "リボン"):
            say(f"欲しいものリストに{item}を追加して")
        self.assertIn("1番はリボン、3番はそり", say("欲しいものリストの一番目と３番を入れ替えてね"))
        for numbers in ("0番と2番", "1番と4番", "三番と三番"):
            self.assertNotIn("入れ替えた", say(f"プレゼントのリストの{numbers}を交換して"))
            self.assertIn("リボン、絵本、そり", say("プレゼントリストは？"))
        self.assertIn("入れ替えた", say("ほしいものリストの2番と1番をいれかえてください"))
        self.request.assert_not_called()
        self.assertEqual(say("2番と1番を入れ替えて"), "雑談なのだ。")
        self.assertEqual(say("プレゼントリストの1番と3番を交換してもいい？"), "雑談なのだ。")
        self.assertIn("絵本、リボン、そり", say("プレゼントリストは？"))

    def test_story_supports_interruptions_and_four_distinct_endings(self):
        say = self.bot.reply
        endings = set()
        for path, decision, expected in [
            ("森に行く", "鈴を鳴らす", "帽子"), ("もり", "二番", "ハモった"),
            ("屋根を探す", "ソリで", "天の川"), ("２番", "はしごを使う", "ツリー"),
        ]:
            opening = say("サンタもん、クリスマスの物語を聞かせて")
            self.assertIn("スパークガレージ", opening)
            choices = say(path)
            self.assertIn("ごきげん", say("元気？", "機嫌はごきげん。"))
            self.assertEqual(say("お話の続き"), choices)
            ending = say(decision)
            self.assertIn(expected, ending)
            self.assertLessEqual(max(map(len, (opening, choices, ending))), 40)
            endings.add(ending)
        self.assertEqual(len(endings), 4)
        self.request.assert_not_called()
        self.assertEqual(say("はしご"), "雑談なのだ。")
        say("選べるお話を始めて")
        self.assertIn("ここまで", say("お話をやめて"))
        self.assertEqual(say("森"), "雑談なのだ。")
        say("クリスマスのお話して")
        self.bot.clear()
        self.assertEqual(say("屋根"), "雑談なのだ。")

    def test_rewind_a_story_before_or_after_the_ending(self):
        say = self.bot.reply
        opening = say("クリスマスのお話を聞かせて")
        self.assertEqual(say("物語を一つ戻して"), opening)
        forest = say("森")
        self.assertEqual(say("お話の前の場面に戻って"), opening)
        roof = say("光で選んで", "明るさは255/255。")
        self.assertIn("天の川", say("そり"))
        self.assertEqual(say("お話を１つ前に戻してね"), roof)
        self.assertIn("ツリー", say("はしご"))
        self.assertEqual(say("物語をひとつ戻して"), roof)
        self.assertEqual(say("物語を一つ戻して"), opening)
        self.assertEqual(say("森"), forest)
        self.assertIn("帽子", say("鈴"))
        self.request.assert_not_called()
        self.assertEqual(say("はしご"), "雑談なのだ。")
        self.assertIn("ここまで", say("物語をやめて"))
        self.assertEqual(say("物語を一つ戻して"), "雑談なのだ。")
        say("クリスマスの物語")
        say("屋根")
        say("クリスマスの物語")
        self.assertEqual(say("物語を一つ戻して"), opening)
        say("屋根")
        self.bot.clear()
        self.assertEqual(say("物語を一つ戻して"), "雑談なのだ。")

    def test_repeat_does_not_regenerate_evict_or_turn_a_song_into_speech(self):
        from carols import Repertoire

        say = self.bot.reply
        self.assertIn("まだ返事", say("もう一度言って"))
        say("こんにちは")
        say("君の名前は？")
        last = say("どんな空が好き？")
        self.assertEqual(last, "雑談なのだ。")
        original = tuple(self.bot._turns)
        for request in ("サンタもん、もう1回言って！", "さっきの返事をもう一度聞かせて", "もういっかいいって"):
            self.assertEqual(say(request), last)
        self.assertEqual(tuple(self.bot._turns), original)
        self.bot.clear()
        self.assertIn("まだ返事", say("もう一回言って"))
        songs = Repertoire()
        song = songs.choose("ジングルベルを歌って")
        self.bot.remember("歌って", f"「{song.title}」を歌ったのだ！")
        self.assertIsNone(songs.choose("もう一回言って"))
        self.assertIn("アンコール", say("もう一回言って"))
        self.assertEqual(songs.choose("もう一回"), song)
        self.request.assert_called_once()

    def test_share_whole_presents_and_tell_the_remainder(self):
        for phrase, expected in [
            ("お菓子を１０個、３人で分けたら？", "ひとり3個ずつ。1個余る"),
            ("十二枚のクッキーを四人で分けると一人何枚？", "ひとり3枚ずつ。ぴったり"),
            ("プレゼント2箱を3人に配ったら？", "ひとり0箱ずつ。2箱余る"),
            ("サンタもん、二十一個の飴を十人に配って！", "ひとり2個ずつ。1個余る"),
            ("10個を0人で分けると", "0人には分けられない"),
            ("1袋を零人に配るなら？", "0人には分けられない"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(self.bot.reply(phrase).startswith(expected))
        self.request.assert_not_called()
        for phrase in ("3人で分けるなら何がいい？", "10個を3人で分けないで", "10.5個を3人で分けたら？"):
            self.assertEqual(self.bot.reply(phrase), "雑談なのだ。")

    def test_capabilities_follow_the_current_board_without_guessing_direction(self):
        partial = "チップ温度は25度。明るさは0/255。振られた回数は0回。"
        full = partial + "磁場は33マイクロテスラ。"
        self.assertIn("USB", self.bot.reply("今は何が測れる？", "本体は未接続。"))
        self.assertIn("届いていない", self.bot.reply("測れるものを教えて"))
        self.assertIn("チップ温度、明るさ、振られた回数", self.bot.reply("使えるセンサーは？", partial))
        self.assertIn("届いていない", self.bot.reply("磁場は測れる？", partial))
        self.assertIn("33マイクロテスラ", self.bot.reply("地磁気の強さがわかるの？", full))
        self.assertIn("明るさ、磁場、振られた回数", self.bot.reply("何を測れますか？", full))
        self.assertIn("わからない", self.bot.reply("北はどっち？", full))
        self.assertIn("わからない", self.bot.reply("方角を教えて", full))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("北の国ってどこ？", full), "雑談なのだ。")
