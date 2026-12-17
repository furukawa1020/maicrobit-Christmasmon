"""会話の流れと本体から届いたデータを、実機やモデルなしで検証する。"""

from datetime import datetime
import unittest
from unittest.mock import patch

from brain import Brain


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.bot = Brain()
        mock = patch.object(self.bot, "_request", return_value={"message": {"content": "雑談なのだ。"}})
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def test_now_refreshes_only_the_last_sensor_question(self):
        say = self.bot.reply
        before = "チップ温度は22度。明るさは180/255。"
        after = "チップ温度は23度。明るさは0/255。"
        self.assertIn("180", say("サンタもん、明るさを教えて", before))
        self.assertIn("今は0", say("今は？", after))
        self.assertIn("今は0", say("もう一度言って", before))
        self.assertIn("測れない", say("今はどう？", "本体は未接続。"))
        self.assertIn("180", say("もう一度測って", before))
        self.assertIn("22度", say("温度と明るさは？", before))
        self.assertEqual(say("いまは？", after), "チップ温度は23度。明るさは0。")
        self.request.assert_not_called()
        say("ありがとう")
        self.assertEqual(say("今は？", after), "雑談なのだ。")
        say("温度は？", before)
        self.bot.remember("歌って", "歌ったのだ！")
        self.assertEqual(say("今は？", after), "雑談なのだ。")
        say("温度は？", before)
        self.bot.clear()
        self.assertEqual(say("今は？", after), "雑談なのだ。")

    def test_recheck_threshold_reuses_condition_and_reads_fresh_data(self):
        say = self.bot.reply
        self.assertIn("ううん、", say("温度は二十五度以上？", "チップ温度は24度。"))
        self.assertIn("うん、チップ温度は25度", say("今は？", "チップ温度は25度。"))
        self.assertIn("測れない", say("今はどう？", "本体は未接続。"))
        self.assertIn("ううん、", say("もう一度測って", "チップ温度は-1度。"))
        self.assertIn("うん、", say("明るさは100未満？", "明るさは99/255。"))
        self.assertIn("ううん、明るさは100", say("いまは？", "明るさは100/255。"))
        self.request.assert_not_called()
        for end in (self.bot.clear, lambda: say("ありがとう"), lambda: self.bot.remember("歌って", "歌ったよ")):
            say("温度は25度以上？", "チップ温度は26度。")
            end()
            self.assertEqual(say("今は？", "チップ温度は26度。"), "雑談なのだ。")

    def test_light_percent_uses_the_raw_fraction_and_not_rounded_display(self):
        say = self.bot.reply
        self.assertIn("約0%", say("明るさは何パーセント？", "明るさは0/255。"))
        self.assertIn("約100%", say("今は？", "明るさは255/255。"))
        self.assertIn("約49.8%", say("明るさは何％？", "明るさは127/255。"))
        for phrase, light, verdict in [
            ("明るさは50%以上？", 127, "ううん、"),
            ("明るさは５０パーセント以上？", 128, "うん、"),
            ("明るさは49.8%以下？", 127, "ううん、"),
            ("明るさは100％未満？", 255, "ううん、"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertTrue(say(phrase, f"明るさは{light}/255。").startswith(verdict))
        self.assertIn("測れない", say("明るさは何パーセント？"))
        self.assertIn("100パーセント", say("明るさは101%以上？", "明るさは255/255。"))
        self.request.assert_not_called()
        self.assertEqual(say("明るさを50%にして", "明るさは128/255。"), "雑談なのだ。")

    def test_only_explicit_samples_enter_the_last_five_stats_per_sensor(self):
        say = self.bot.reply
        self.assertIn("測定を始めて", say("明るさの平均は？", "明るさは120/255。"))
        self.assertIn("1回", say("今の明るさをメモして", "明るさは0/255。"))
        say("明るさを覚えて", "明るさは127/255。")
        say("温度をメモして", "チップ温度は-3度。")
        self.assertIn("メモできない", say("明るさをメモして", "本体は未接続。"))
        say("明るさをサンプルに追加して", "明るさは25/255。")
        self.assertIn("2回の平均は12.5。最小0、最大25", say("明るさの平均値を教えて"))
        for reading in (50, 75, 100, 125):
            say("明るさをメモして", f"明るさは{reading}/255。")
        self.assertIn("5回の平均は75。最小25、最大125", say("明るさの測定結果"))
        say("明るさのメモを消して")
        self.assertIn("測定を始めて", say("明るさの平均は？"))
        self.assertIn("平均は-3度", say("チップ温度の平均は？"))
        self.assertIn("127のまま", say("明るさは変わった？", "明るさは127/255。"))
        self.bot.clear()
        self.assertIn("測定を始めて", say("温度の平均は？"))
        self.request.assert_not_called()

    def test_undo_only_the_latest_sample_without_changing_the_baseline(self):
        say = self.bot.reply
        self.assertIn("まだない", say("温度の最後のメモを消して"))
        say("チップの温度を覚えて", "チップ温度は30度。")
        say("明るさをメモして", "明るさは70/255。")
        for value in (-2, 18):
            say("温度をメモして", f"チップ温度は{value}度。")
        undone = say("温度の最後のメモを消して", "本体は未接続。")
        self.assertIn("18度", undone)
        self.assertIn("残りは1件", undone)
        self.assertIn("平均は-2度", say("チップ温度の測定結果"))
        self.assertIn("残りは0件", say("温度の直近の測定メモを取り消してね"))
        self.assertIn("測定を始めて", say("温度の平均は？"))
        self.assertIn("平均は70", say("明るさの平均は？"))
        self.assertIn("5度減った", say("温度は変わった？", "チップ温度は25度。"))
        self.request.assert_not_called()
        self.assertEqual(say("明るさの最後のメモを消してもいい？"), "雑談なのだ。")
        self.assertIn("平均は70", say("明るさの平均は？"))

    def test_median_of_saved_measurements_preserves_the_order_and_sample_count(self):
        say = self.bot.reply
        self.assertIn("測定を始めて", say("明るさの中央値は？", "明るさは140/255。"))
        for value in (-4, 1):
            say("温度をメモして", f"チップ温度は{value}度。")
        self.assertIn("2回の中央値は-1.5度", say("温度の中央値を教えて"))
        for value in (0, 30, 10, 20, 255, 15):
            say("明るさをメモして", f"明るさは{value}/255。")
        self.assertIn("5回の中央値は20", say("明るさの中央値は？", "明るさは200/255。"))
        self.assertIn("5回の平均は66", say("明るさの平均は？"))
        self.assertIn("15を取り消した", say("明るさの最後のメモを消して"))
        self.assertIn("4回の中央値は25な", say("明るさの中央値"))
        self.assertIn("回数は合計", say("振った回数の中央値は？"))
        self.bot.clear()
        self.assertIn("測定を始めて", say("温度の中央値は？"))
        self.request.assert_not_called()

    def test_shake_counter_wrap_or_restart_invalidates_only_that_reference(self):
        say = self.bot.reply
        say("明るさを覚えて", "明るさは100/255。")
        for old, new in ((255, 0), (17, 2)):
            say("振った回数を覚えて", f"振られた回数は{old}回。")
            result = say("振った回数はどう変わった？", f"振られた回数は{new}回。")
            self.assertIn("一周か再起動", result)
            self.assertNotIn("減った", result)
            self.assertIn("先に", say("振った回数は変わった？", "振られた回数は20回。"))
        say("振った回数を覚えて", "振られた回数は1回。")
        self.assertIn("2回増えた", say("振った回数は変わった？", "振られた回数は3回。"))
        self.assertIn("100減った", say("明るさは変わった？", "明るさは0/255。"))
        self.request.assert_not_called()

    def test_nickname_persists_until_changed_forgotten_or_cleared(self):
        say = self.bot.reply
        self.assertIn("ゆき", say("サンタもん、ぼくのことはゆきって呼んでね"))
        for _ in range(4):
            say("ありがとう")
        self.assertIn("ゆき", say("おはよう！"))
        self.assertIn("ゆき", say("ぼくの呼び名は？"))
        self.assertIn("ひかり", say("私をひかりと呼んでください"))
        self.assertNotIn("ゆき", str(self.bot._turns))
        self.assertIn("8文字", say("とてもとても長い呼び名って呼んで"))
        self.assertIn("ひかり", say("メリークリスマス！"))
        self.assertIn("忘れた", say("呼び名を忘れて"))
        self.assertNotIn("ひかり", say("こんにちは"))
        self.request.assert_not_called()
        say("星の色は？")
        self.assertNotIn("ひかり", str(self.request.call_args))
        say("ソラって呼んで")
        self.bot.clear()
        self.assertNotIn("ソラ", say("こんばんは"))
        self.assertEqual(say("大きな声で呼んで"), "雑談なのだ。")
        self.assertEqual(say("もっと呼んで"), "雑談なのだ。")
        self.assertEqual(say("ぼくをゆきって呼んでほしくない"), "雑談なのだ。")

    def test_numbered_wishes_are_replaced_in_place_and_only_after_validation(self):
        say = self.bot.reply
        self.assertIn("まだ何も", say("欲しいものリストの一番目は？"))
        for item in ("絵本", "鈴", "靴下"):
            say(f"欲しいものリストに{item}を追加して")
        self.assertIn("鈴", say("プレゼントリストの２番は何？"))
        self.assertIn("変えた", say("欲しいものリストの二番目をロボットに変えて"))
        self.assertIn("ロボット", say("ほしいものリストの2番目を教えて"))
        self.assertIn("もうリストにある", say("プレゼントリストの2番を絵本にして"))
        self.assertIn("まだ何も", say("プレゼントリストの0番目をケーキにして"))
        self.assertIn("まだ何も", say("プレゼントリストの4番目をケーキにして"))
        self.assertIn("8文字", say("欲しいものリストの二番をおおきなおおきな雪だるまにして"))
        self.assertIn("絵本、ロボット、靴下", say("欲しいものリストを読んで"))
        self.request.assert_not_called()
        self.assertEqual(say("2番目を鉛筆にして"), "雑談なのだ。")

    def test_light_can_guide_both_choices_but_only_during_a_story(self):
        say = self.bot.reply
        for first, second, place, ending in [(0, 127, "森", "帽子"), (127, 128, "森", "ハモった"),
                                              (128, 0, "屋根", "天の川"), (255, 255, "屋根", "ツリー")]:
            opening = say("クリスマスの物語を聞かせて")
            self.assertIn("暗いと一番", say("明るさでどう選ぶ？"))
            self.assertIn("わからない", say("明るさで選んで", "本体は未接続。"))
            self.assertEqual(say("お話の続き"), opening)
            next_scene = say("サンタもん、明るさで選んで", f"明るさは{first}/255。")
            self.assertIn(place, next_scene)
            self.assertIn("わからない", say("光で選んで", "明るさは300/255。"))
            self.assertEqual(say("お話の続き"), next_scene)
            self.assertIn(ending, say("光で選んで", f"明るさは{second}/255。"))
        self.request.assert_not_called()
        self.assertEqual(say("明るさで選んで", "明るさは90/255。"), "雑談なのだ。")

    @patch("santa_skills.datetime")
    def test_minutes_remaining_at_noon_midnight_and_on_explicit_days(self, clock):
        clock.now.return_value = datetime(2026, 12, 24, 14, 45, 20)
        for phrase, expected in [
            ("午後3時半まであと何分？", "あと45分"),
            ("今日の十五時五分まで後何分", "あと20分"),
            ("１４：４５まであと何分ですか", "ちょうど"),
            ("今日の午前10時まで何分ある？", "過ぎた"),
            ("明日の午後12時まであと何分？", "明日のその時刻まであと1275分"),
            ("午前12時まであと何分？", "明日のその時刻まであと555分"),
            ("24時まで何分？", "あと555分"),
            ("午後13時まで何分？", "確かめて"),
            ("25時まで何分？", "確かめて"),
            ("14:60まで何分？", "確かめて"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(expected, self.bot.reply(phrase))
        clock.now.return_value = datetime(2026, 12, 31, 23, 59)
        self.assertIn("明日のその時刻まであと1分", self.bot.reply("午前零時まで何分？"))
        self.request.assert_not_called()
        self.assertEqual(self.bot.reply("午後3時半まで何をしよう？"), "雑談なのだ。")

    def test_repeat_input_reports_the_question_and_never_evicts_it(self):
        say = self.bot.reply
        self.assertIn("残っていない", say("さっき何て聞いた？"))
        answer = say("チップの温度は何度？", "チップ温度は23度。")
        for request in ("ぼくさっき何て言った？", "今なんて聞こえた？", "サンタもん、さっき何と聞き取ったの？"):
            result = say(request)
            self.assertIn("チップの温度は何度？", result)
            self.assertNotIn("23度", result)
        self.assertEqual(say("もう一度言って"), answer)
        self.assertEqual(len(self.bot._turns), 1)
        self.bot.remember("雪だるま" * 20, "やっほー！")
        long_input = say("さっき何て聞いた？")
        self.assertIn("最初の部分", long_input)
        self.assertLessEqual(len(long_input), 40)
        self.bot.clear()
        self.assertIn("残っていない", say("今なんて言った？"))
        self.request.assert_not_called()
        self.assertEqual(say("さっき誰に聞いた？"), "雑談なのだ。")

    def test_only_plain_assistant_messages_reach_speech_or_history(self):
        text = "これは聞き手の発言です。"
        for result in (
            {"message": {"role": "user", "content": text}},
            {"message": {"role": "tool", "content": text}},
            {"message": {"role": None, "content": text}},
            {"message": {"role": "assistant", "content": text, "tool_calls": [{"name": "test"}]}},
            {"message": {"content": text}, "tool_calls": [{}]},
            {"message": {"content": text, "function_call": {"name": "test"}}},
            {"message": {"content": text}, "role": "user"},
            {"message": {"content": text, "role": "assistant"}, "role": "tool"},
            {"message": {"content": text}, "function_call": {"name": "test"}},
            {"message": {"content": text}, "done_reason": "tool_calls"},
            {"message": {"content": text}, "finish_reason": "function_call"},
            {"message": {"content": text, "done_reason": "tool_call"}},
            {"message": text},
        ):
            with self.subTest(result=result):
                self.request.return_value = result
                self.assertNotIn(text, self.bot.reply("好きな音は？"))
                self.assertIn("もう一度", self.bot.last_error)
                self.assertFalse(self.bot._turns)
        for fields in ({"role": "assistant", "tool_calls": []}, {}):
            self.request.return_value = {"message": {"content": "鈴の音なのだ！", **fields},
                                         "role": "assistant", "done_reason": "stop"}
            self.assertEqual(self.bot.reply("どんな音？"), "鈴の音なのだ！")
            self.assertFalse(self.bot.last_error)

    def test_truncated_answers_never_replace_the_last_complete_turn(self):
        previous = self.bot.reply("こんにちは")
        for nested in (False, True):
            for field in ("done_reason", "finish_reason"):
                for reason in ("length", "max_tokens"):
                    with self.subTest(nested=nested, field=field, reason=reason):
                        message = {"content": "帽子をかぶったら"}
                        result = {"message": message, "done_reason": "stop"}
                        (message if nested else result)[field] = reason
                        self.request.return_value = result
                        self.assertNotIn("帽子", self.bot.reply("その先は？"))
                        self.assertTrue(self.bot.last_error)
                        self.assertEqual(self.bot.reply("もう一度言って"), previous)
                        self.assertEqual(len(self.bot._turns), 1)
        self.request.return_value = {"message": {"content": "雪なのだ。", "finish_reason": "stop"}}
        self.assertEqual(self.bot.reply("その先は？"), "雪なのだ。")

    def test_adjacent_repeated_sentences_leave_space_for_the_answer(self):
        for raw, expected in (
            ("うん！うん！赤が好きなのだ。", "うん！赤が好きなのだ。"),
            ("鈴なのだ。 鈴なのだ！鈴なのだ!!一緒に鳴らそう。", "鈴なのだ。一緒に鳴らそう。"),
            ("うん。うん。うん。", "うん。"),
            ("「メリー！メリー！」って呼ぶのだ。鈴が鳴るよ！", "「メリー！メリー！」って呼ぶのだ。鈴が鳴るよ！"),
            ("手を振って、手を振って！いくよ！", "手を振って、手を振って！いくよ！"),
            ("雪だよ。雪だるまだよ。", "雪だよ。雪だるまだよ。"),
        ):
            with self.subTest(raw=raw):
                self.request.return_value = {"message": {"content": raw}}
                self.assertEqual(self.bot.reply("好きなものを教えて"), expected)
                self.assertEqual(self.bot._turns[-1][1], expected)
