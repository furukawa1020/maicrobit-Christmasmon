from types import SimpleNamespace
import unittest

from show_games import SignalGame, signal_request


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
