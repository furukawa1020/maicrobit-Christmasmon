"""Gesture games using synthetic accelerometer and light readings."""
from math import cos, radians, sin
from types import SimpleNamespace
import unittest

from santa_chat import SENSOR_GAMES


def sample(angle=0, radius=600, z=800, light=150):
    return SimpleNamespace(x=round(radius*cos(radians(angle))),
                           y=round(radius*sin(radians(angle))), z=z, light=light)


class HostGameTests(unittest.TestCase):
    def test_complete_turn(self):
        factory, match = SENSOR_GAMES["wreath"]
        self.assertTrue(match("サンタもん、リースゲームを始めて"))
        self.assertFalse(match("リースゲームはやめて"))
        for sign in (-1, 1):
            game = factory(0)
            for i in range(36):
                self.assertFalse(game.sample(i / 10, sample(170 + sign*i*10)))
            self.assertTrue(game.sample(3.6, sample(170)))

    def test_swing_gaps_and_acceleration_do_not_close_circle(self):
        factory = SENSOR_GAMES["wreath"][0]
        g = factory(0)
        for i, angle in enumerate([0, 30, 60, 30] * 20):
            self.assertFalse(g.sample(i / 10, sample(angle)))
        for i, angle in enumerate(range(0, 330, 30)):
            self.assertFalse(g.sample(8 + i / 10, sample(angle)))
        self.assertFalse(g.sample(11, sample(330)))
        self.assertEqual(g.total, 0)
        self.assertFalse(g.sample(11.1, sample(0, radius=1600)))
        self.assertIsNone(g.angle)
        g.sample(11.2, sample(90))
        g.sample(11.3, sample(-90))
        self.assertEqual(g.total, 0)
