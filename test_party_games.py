from types import SimpleNamespace
import unittest

from carols import BELLS, SPARK
from party_games import TiltSelector, tilt_request
from party_games import ClapGame, rhythm_request


class ClapTests(unittest.TestCase):
    def run_beats(self, hits):
        g = ClapGame(0)
        for i in range(200):
            high = i in hits or 40 <= i <= 53
            g.sample(i / 50, SimpleNamespace(mic=True, level=700 if high else 90))
        return g

    def test_echo_duplicate_and_long_sound_are_excluded(self):
        self.assertTrue(rhythm_request("手拍子ゲームを始めて"))
        g = self.run_beats([60, 64, 90, 120, 150])
        self.assertIn("100 BPM", g.success)
        self.assertFalse(g.failed)
        self.assertEqual(len(g.hits), 4)

    def test_inconsistent_spacing_and_muted_microphone(self):
        bad = self.run_beats([60, 78, 120, 150])
        self.assertIn("ずれ", bad.failed)
        g = self.run_beats([80])
        self.assertFalse(g.sample(4, SimpleNamespace(mic=False)))
        self.assertIn("マイク", g.failed)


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
