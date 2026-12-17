from types import SimpleNamespace
import unittest

from carols import BELLS, SPARK
from party_games import TiltSelector, tilt_request


class TiltTests(unittest.TestCase):
    def setUp(self):
        self.game = TiltSelector(0)
        self.now = 0

    def hold(self, x, n=7):
        for _ in range(n):
            self.now += .1
            done = self.game.sample(self.now, SimpleNamespace(x=x, y=0, z=800 if x else 1000))
        return done

    def test_requires_level_before_and_after_a_stable_choice(self):
        self.assertTrue(tilt_request("サンタもん、傾けて選曲して"))
        self.assertFalse(tilt_request("選曲ゲームはしないで"))
        self.hold(600)
        self.assertIsNone(self.game.choice)
        self.hold(0)
        self.hold(-600)
        self.assertIs(self.game.choice, BELLS)
        self.hold(600)
        self.assertIs(self.game.choice, SPARK)
        self.assertFalse(self.hold(0, 2))
        self.assertTrue(self.hold(0))

    def test_motion_spike_and_gap_do_not_confirm(self):
        self.hold(0)
        self.hold(1500)
        self.hold(-600, 2)
        self.assertFalse(self.hold(0))
        self.hold(600)
        self.now += 1
        self.assertFalse(self.hold(0))
        self.assertIsNone(self.game.choice)
