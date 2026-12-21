"""Exercise local dialogue with paired and missing board values."""
from unittest import TestCase
from unittest.mock import Mock

from brain import Brain


def frame(light, field):
    return f"明るさは{light}/255。磁場は{field}マイクロテスラ。"


class LabTests(TestCase):
    def test_correlation_needs_both_axes_to_vary(self):
        query = "光と磁場の相関は"
        self.record((30, 5), (30, 10))
        self.assertIn("3組", self.ask(query))
        self.record((30, 4))
        self.assertIn("一定", self.ask(query))
        for values, expected in [((1, 1, 1), "一定"), ((1, 2, 3), "正の"),
                                 ((3, 2, 1), "約-1"), ((1, 2, 1), "ゼロ")]:
            self.bot.clear()
            self.record(*enumerate(values))
            self.assertIn(expected, self.ask(query))

    def test_prediction_is_bounded_by_observations(self):
        query = "明るさ八十で磁場を予測して"
        self.assertIn("3組", self.ask(query))
        self.record((70, 40), (70, 40), (70, 40))
        self.assertIn("一定", self.ask(query))
        self.record((100, 25))
        self.assertIn("約35マイクロテスラ", self.ask(query))
        for x in (69, 101):
            self.assertIn("70から100", self.ask(f"明るさ{x}で磁場を予測して"))
        self.bot.clear()
        self.record((0, 0), (10, 0), (20, 100))
        self.assertIn("負になる", self.ask("明るさ0で磁場を予測して"))

    def test_leave_one_pair_out(self):
        query = "磁場予測の誤差は"
        self.record((0, 0), (0, 0), (0, 0))
        self.assertIn("4組", self.ask(query))
        self.record((1, 1))
        self.assertIn("一定", self.ask(query))
        self.record((2, 2))
        self.assertIn("約0マイクロテスラ", self.ask(query))
        self.bot.clear()
        self.record((0, 2), (0, 4), (10, 2), (10, 8))
        self.assertIn("約4マイクロテスラ", self.ask(query))
        self.assertIn("明るさは0、磁場は2", self.ask("実験ノートの1番は"))

    def test_seats_are_bounded_and_separate_from_experiment(self):
        add = "ここは赤い席と覚えて"
        self.assertIn("両方", self.ask(add))
        self.assertIn("まだない", self.ask("場所の見本は"))
        for i in range(10):
            self.ask(add, frame(i, 20))
        self.assertIn("赤い席は8組", self.ask("場所の見本は"))
        self.assertEqual(self.bot._winter_lab.seats["赤い席"][0], (2, 20))
        for j in range(5):
            self.ask(f"ここは{j}席と覚えて", frame(10, j))
        self.assertIn("6席まで", self.ask("ここは青い席と覚えて", frame(40, 30)))
        self.assertIn("0組", self.ask("実験ノートの1番は"))
        self.bot.clear()
        self.assertIn("まだない", self.ask("席の見本は"))

    def test_seat_vote_handles_scaling_missing_and_equal_distances(self):
        q = "どの席にいる"
        self.assertIn("2席", self.ask(q))
        self.ask("ここは赤い席と覚えて", frame(30, 300))
        self.ask("ここは青い席と覚えて", frame(50, 1000))
        self.assertIn("そろわない", self.ask(q))
        self.assertIn("同点", self.ask(q, frame(40, 650)))
        self.assertIn("青い席", self.ask(q, frame(50, 600)))
        self.assertIn("赤い席", self.ask(q, frame(30, 300)))
        self.ask("ここは青い席と覚えて", frame(30, 300))
        self.assertIn("同点", self.ask(q, frame(30, 300)))
        self.bot.clear()
        for i in range(4):
            self.ask(f"ここは{i}席と覚えて", frame(50, 90 if i % 2 else 110))
        self.assertIn("同点", self.ask(q, frame(50, 100)))

    def test_seat_check_hides_each_example(self):
        q = "席当ての練習結果は"
        for seat in ("赤い席", "青い席"):
            self.ask(f"ここは{seat}と覚えて", frame(10, 30))
        self.assertIn("2組以上", self.ask(q))
        self.ask("ここは赤い席と覚えて", frame(11, 30))
        self.ask("ここは青い席と覚えて", frame(21, 30))
        result = self.ask(q)
        self.assertIn("赤い席を青い席", result)
        self.assertIn("4組中0組", result)
        self.assertIn("赤い席は2組", self.ask("場所の見本は"))
        self.bot.clear()
        for v, seat in [(1, "赤い席"), (100, "青い席")]:
            for delta in range(2):
                self.ask(f"ここは{seat}と覚えて", frame(v+delta, v))
        self.assertIn("4組中4組正解", self.ask(q))

    def test_relearn_only_one_named_location(self):
        for seat, x in [("左の席", 4), ("右の席", 24)]:
            self.ask(f"ここは{seat}と覚えて", frame(x, 30))
        self.assertIn("見本はない", self.ask("の席の見本を消して"))
        self.assertIn("1組消した", self.ask("左の席の見本を消して"))
        self.assertIn("2席以上", self.ask("どの席にいる", frame(23, 30)))
        self.assertIn("右の席は1組", self.ask("席の見本は"))
        self.ask("ここは左の席と覚えて", frame(25, 30))
        self.assertIn("右の席", self.ask("どの席にいる", frame(4, 30)))

    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply

    def record(self, *points):
        for point in points:
            self.ask("同時に測って", frame(*point))

    def test_samples_are_aligned_and_capped(self):
        for data in ("", frame(256, 50), frame(33, -1), "明るさは10/255。"):
            self.assertIn("両方", self.ask("同時に測って", data))
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
        self.record(*((i, 50-i) for i in range(21)))
        self.assertIn("明るさは1、磁場は49", self.ask("実験ノートの一番目は"))
        self.assertIn("明るさは20、磁場は30", self.ask("実験ノートの二十番を読んで"))
        self.assertIn("20組", self.ask("実験ノートの0番は"))
        self.ask("実験ノートを消して")
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
        self.record((1, 2))
        self.bot.clear()
        self.assertIn("0組", self.ask("実験ノートの1番目は"))
