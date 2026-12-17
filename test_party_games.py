from types import SimpleNamespace
import unittest

from carols import BELLS, SPARK
from party_games import TiltSelector, tilt_request
from party_games import ClapGame, rhythm_request
from party_games import FreezeGame, freeze_request
from party_games import ShadeGame, shade_request


class ShadeTests(unittest.TestCase):
    def setUp(self):
        self.g = ShadeGame(0)
        self.now = 0

    def sample(self, light, n=4):
        for _ in range(n):
            self.now += .26
            won = self.g.sample(self.now, SimpleNamespace(light=light))
        return won

    def test_two_light_levels_and_interrupted_hold(self):
        self.assertTrue(shade_request("影合わせゲーム"))
        for high, low in ((200, 20), (70, 15)):
            self.g = ShadeGame(self.now)
            self.sample(high)
            self.sample(low)
            half = (high + low) // 2
            self.assertFalse(self.sample(half))
            self.sample(high, 1)
            self.assertIn("覆って", self.g.hint)
            self.assertFalse(self.sample(half))
            self.assertTrue(self.sample(half, 1))

    def test_recalibrate_on_insufficient_contrast_or_gap(self):
        self.sample(120)
        self.sample(105, 27)
        self.assertIsNone(self.g.high)
        self.sample(110)
        self.sample(20)
        self.sample(65)
        self.now += 1
        self.assertFalse(self.sample(65, 1))
        self.assertIsNone(self.g.low)


class FreezeTests(unittest.TestCase):
    def samples(self, game, moving=True, cheat=False):
        streak = 0
        for tick in range(200):
            if game.phase == "stop":
                streak += 1
                x = 400 if streak == 3 or (cheat and streak > 3) else 0
            elif game.phase == "grace":
                x = 0
            else:
                streak = 0
                x = (400 if tick % 6 < 3 else -400) if moving else 0
            if game.sample(tick * .1, SimpleNamespace(x=x, y=0, z=-950)):
                return True
            if game.failed:
                return False
        self.fail("game never settled")

    def test_move_then_stop_with_one_bad_sample(self):
        self.assertTrue(freeze_request("だるまさんが転んだ"))
        from unittest.mock import patch
        for delay in (2.4, 3.17, 4.5):
            with patch("party_games.random.uniform", return_value=delay):
                self.assertTrue(self.samples(FreezeGame(0)))

    def test_cannot_win_by_not_moving_or_ignoring_stop(self):
        self.assertFalse(self.samples(FreezeGame(0), moving=False))
        self.assertFalse(self.samples(FreezeGame(0), cheat=True))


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
