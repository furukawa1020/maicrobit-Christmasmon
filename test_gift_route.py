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
