from types import SimpleNamespace
import unittest

from show_games import SignalGame, SnowMaze, signal_request, snow_request
from show_games import ShakeGame, shake_request


class ShakeTests(unittest.TestCase):
    def test_wraparound_motion_and_rest(self):
        self.assertTrue(shake_request("ふりふりゲームを始めて"))
        g = ShakeGame(0)
        g.target = 2
        f = SimpleNamespace(x=0, y=0, z=980, playing=True, shakes=254)
        self.assertFalse(g.sample(0, f))
        f.shakes = 0
        for i in range(1, 7):
            self.assertFalse(g.sample(i * .25, f))
        self.assertEqual(g.count, 2)
        f.playing = False
        f.x = 900
        self.assertFalse(g.sample(1.75, f))
        f.x = 0
        for i in range(8, 12):
            self.assertFalse(g.sample(i * .25, f))
        self.assertTrue(g.sample(3, f))

    def test_one_too_many(self):
        g = ShakeGame(0)
        f = SimpleNamespace(shakes=0)
        g.sample(0, f)
        f.shakes = g.target + 1
        self.assertFalse(g.sample(.3, f))
        self.assertIn("振りすぎ", g.failed)


class MazeTests(unittest.TestCase):
    def setUp(self):
        self.g = SnowMaze(0)

    def move(self, x, y, n, dt=.05):
        for _ in range(n):
            if self.g.sample(self.g.last + dt, SimpleNamespace(x=x, y=y, z=-850)):
                return True
        return False

    def test_wall_and_communication_gap(self):
        self.assertTrue(snow_request("雪玉迷路を始めて"))
        self.assertFalse(snow_request("雪玉迷路はしないで"))
        self.move(600, 0, 10, .3)
        self.assertLess(self.g.x, 1)
        self.move(0, 600, 1, 1.5)
        self.assertEqual(self.g.y, .5)
        self.assertEqual(self.g.hint.count("●"), 1)

    def test_route_from_start_to_star_requires_level_finish(self):
        # Roll against the south wall, east wall, south edge and east edge.
        for x, y in [(0, 600), (600, 0), (0, 600), (600, 0)]:
            self.assertFalse(self.move(x, y, 32))
        self.assertIn("水平", self.g.hint)
        self.assertTrue(self.move(0, 0, 20))


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.g = SignalGame(0)
        self.g.pattern = ["短", "長", "短"]
        self.now = 0

    def sample(self, light, dt=.25):
        self.now += dt
        return self.g.sample(self.now, SimpleNamespace(light=light))

    def pulse(self, n):
        for _ in range(n):
            self.sample(8)
        return self.sample(95)

    def test_hysteresis_and_three_marks(self):
        self.assertTrue(signal_request("サンタもん、光の合図ゲーム！"))
        self.assertFalse(signal_request("合図ゲームをやめて"))
        self.sample(100)
        self.sample(10)
        self.sample(57)
        self.assertFalse(self.sample(80))
        self.assertEqual(self.g.step, 1)
        self.assertFalse(self.pulse(8))
        self.assertTrue(self.pulse(2))
        self.assertTrue(self.pulse(2))

    def test_unreliable_pulses_do_not_advance(self):
        self.sample(100)
        self.pulse(1)
        self.pulse(5)
        self.sample(5)
        self.sample(99, 2)
        self.assertEqual(self.g.step, 0)
        self.assertFalse(self.g.failed)
        self.assertFalse(self.pulse(7))
        self.assertIn("1番目", self.g.failed)
