"""Delivery dialogue and independent path oracles for tiny maps."""
from itertools import permutations, pairwise
from unittest import TestCase
from unittest.mock import Mock

from brain import Brain
from gift_route import GARAGE, ORIGIN, Tour


def brute(homes):
    points = {GARAGE: ORIGIN, **homes}
    return min(sum(sum(abs(m-n) for m, n in zip(points[a], points[b]))
                   for a, b in pairwise((GARAGE, *p, GARAGE))) for p in permutations(homes))


class DeliveryTests(TestCase):
    def test_required_first_delivery_uses_return_and_no_map_mutation(self):
        command = "白い家を最初に配達して"
        self.assertIn("地図にない", self.ask(command))
        self.ask("白い家は東1北1")
        self.assertIn("合計4歩、最短との差は0歩", self.ask(command))
        self.ask("赤い家は東0北1")
        self.ask("緑の家は東1北0")
        before = self.ask("最短の配達順は")
        answer = self.ask(command)
        self.assertTrue(answer.startswith("白い家、"))
        self.assertIn("合計6歩、最短との差は2歩", answer)
        self.assertEqual(before, self.ask("最短の配達順は"))

    def test_capacity_allows_non_adjacent_grouping(self):
        self.assertIn("1軒以上", self.ask("一度に0軒ずつ配達して"))
        self.assertIn("教えて", self.ask("一度に2軒ずつ配達して"))
        for label, direction in zip("甲乙丙丁", ("東3", "西4", "東4", "西3")):
            self.ask(f"{label}家は{direction}北0")
        for n, trips, total in [("一", 4, 28), ("二", 2, 16), ("4", 1, 16)]:
            answer = self.ask(f"一度に{n}軒ずつ配達して")
            self.assertIn(f"{trips}便で最短{total}歩", answer)
        cost, groups = Tour(self.game.houses).reloads(2)
        self.assertEqual(cost, 16)
        self.assertEqual(set(map(frozenset, groups)),
                         {frozenset(["甲家", "丙家"]), frozenset(["乙家", "丁家"])})

    def test_parallel_sleds_balance_work_not_only_total(self):
        q = "そり二台で配達して"
        self.assertIn("2軒以上", self.ask(q))
        self.setup_map()
        self.ask("緑の家は西4南4")
        self.assertIn("長い方は18歩", self.ask(q))
        homes = self.game.houses
        longest, total, a, b = Tour(homes).tandem()
        self.assertCountEqual(homes, a + b)
        assignments = []
        for mask in range(1, 2**len(homes)-1):
            sides = [{k: p for i, (k, p) in enumerate(homes.items()) if mask >> i & 1 == group}
                     for group in range(2)]
            x, y = map(brute, sides)
            assignments.append((max(x, y), x+y))
        self.assertEqual((longest, total), min(assignments))

    def test_closures_apply_to_all_variants_and_can_be_lifted(self):
        self.ask("赤い家は東3北0")
        self.ask("青い家は西1北0")
        self.assertIn("建物", self.ask("東3北0は通行止め"))
        self.assertIn("建物", self.ask("東0北0は通行止め"))
        self.assertIn("地図の外", self.ask("東22北0は通行止め"))
        self.assertIn("最短8歩", self.ask("最短の配達順は"))
        self.ask("東2北0は通行止め")
        self.assertIn("置けない", self.ask("白い家は東2北0"))
        self.assertIn("最短12歩", self.ask("最短の配達順は"))
        self.assertIn("長い方は10歩", self.ask("そり二台で配達して"))
        for road in ("東4北0", "東3北1", "東3南1"):
            self.ask(road + "は通行止め")
        for q in ("最短の配達順は", "一度に2軒ずつ配達して", "赤い家を最初に配達して", "そり二台で配達して"):
            self.assertIn("行けない", self.ask(q))
        self.assertIn("解除した", self.ask("東2北0の通行止めを解除して"))
        self.assertIn("最短8歩", self.ask("最短の配達順は"))
        self.ask("配達地図を消して")
        self.assertFalse(self.game.blocked)

    def test_deliver_against_frozen_absolute_shake_checkpoints(self):
        start, check = "配達に出発", "配達の確認"
        def count(n):
            return f"振られた回数は{n}回。"
        self.assertIn("本体", self.ask(start))
        self.ask("あ家は東2北0")
        self.ask("い家は東4北0")
        self.assertIn("上限", self.ask(start, count(248)))
        self.assertIn("あと2回", self.ask(start, count(8)))
        self.assertIn("あと1回", self.ask(check, count(9)))
        self.assertIn("あと1回", self.ask(check, count(9)))
        self.assertIn("あ家、い家に到着！ガレージまであと3回", self.ask(check, count(13)))
        self.assertIn("配達完了", self.ask(check, count(16)))
        self.assertIn("始めて", self.ask(check, count(17)))
        for bad in (count(8), ""):
            self.ask(start, count(8))
            self.ask(check, count(9))
            self.assertIn("やり直し", self.ask(check, bad))
            self.assertIn("始めて", self.ask(check, count(10)))
        for edit in ("え家は東1北0", "東0南1は通行止め", "配達地図を消して"):
            self.ask(start, count(0))
            self.ask(edit)
            self.assertIn("始めて", self.ask(check, count(2)))

    def test_route_instructions_turn_around_barriers(self):
        q = "赤い家までの道順は"
        self.assertIn("地図にない", self.ask(q))
        self.ask("赤い家は東3北0")
        self.assertIn("東に3歩", self.ask(q))
        self.ask("東2北0は通行止め")
        self.assertIn("東に1歩、北に1歩、東に2歩、南に1歩", self.ask(q))
        for road in ("東4北0", "東3北1", "東3南1"):
            self.ask(road + "は通行止め")
        self.assertIn("行けない", self.ask(q))
        self.ask("青い家は西20南20")
        self.assertIn("西に20歩、南に20歩", self.ask("青い家までの道順を教えて"))

    def test_separate_delivery_savings_preserve_the_map(self):
        query = "別便にするならどの家"
        self.assertIn("2軒以上", self.ask(query))
        self.ask("赤い家は東2北0")
        self.ask("青い家は西4北0")
        self.ask("白い家は東1北0")
        before = self.ask("最短の配達順は")
        self.assertIn("青い家を別便にすると、残りは4歩。8歩", self.ask(query))
        self.assertEqual(before, self.ask("最短の配達順は"))
        self.ask("配達地図を消して")
        for name, point in zip("甲乙丙", ["東1北1", "東1北0", "東0北1"]):
            self.ask(f"{name}家は{point}")
        self.assertIn("短くならない", self.ask(query))

    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply
        self.game = self.bot._gift_route

    def setup_map(self):
        for item in ("赤い家は東三北二", "青い家は西2南1", "白い家は東5北4"):
            self.assertIn("描いたよ", self.ask(item))

    def test_shortest_route_includes_return(self):
        q = "最短の配達順は"
        self.assertIn("教えて", self.ask(q))
        self.setup_map()
        self.assertIn("最短24歩", self.ask(q))
        homes = self.game.houses
        self.assertEqual(homes["青い家"], (-2, -1))
        for i in range(1, 4):
            self.ask(f"{i}番の家は東{i}南{i}")
            tour = Tour(homes)
            steps, order = tour.best(tour.full)
            self.assertCountEqual(homes, order)
            self.assertEqual(steps, brute(homes))

    def test_map_bounds_and_reset(self):
        self.assertIn("建物", self.ask("赤い家は東0南0"))
        self.assertIn("20歩", self.ask("赤い家は東21南0"))
        for i in range(1, 9):
            self.ask(f"{i}番の家は東{i}南0")
        self.assertIn("8軒まで", self.ask("赤い家は西8南0"))
        self.assertIn("建物", self.ask("青い家は東8南0"))
        self.assertIn("16歩", self.ask("最短の配達順は"))
        self.ask("8番の家は東20南0")
        self.assertIn("40歩", self.ask("最短の配達順は"))
        self.ask("配達地図を消して")
        self.assertFalse(self.game.houses)
        self.setup_map()
        self.bot.clear()
        self.assertFalse(self.bot._gift_route.houses)
