"""Exercise the live game state machines from simulated USB samples."""
from types import SimpleNamespace
import unittest

from santa_chat import SENSOR_GAMES
from stage_games import Directions


def frame(x=0, y=0, z=1000, light=160):
    return SimpleNamespace(x=x, y=y, z=z, light=light)


class GestureTests(unittest.TestCase):
    def hold(self, game, start, f):
        return any(game.sample(start + i * .1, f) for i in range(6))

    def test_remember_directions(self):
        factory, matches = SENSOR_GAMES["directions"]
        self.assertTrue(matches("サンタもん、方向記憶ゲームを始めて"))
        self.assertFalse(matches("方向記憶ゲームをやめて"))
        game = factory(0)
        game.sequence = ["←", "↑", "↓"]
        self.hold(game, 1, frame())
        self.assertFalse(game.ready)
        self.hold(game, 4, frame())
        self.assertFalse(any(x in game.hint for x in "←→↑↓"))
        self.hold(game, 4.6, frame(1600))
        self.assertFalse(game.failed)
        self.hold(game, 5.2, frame(-600, 0, 800))
        self.hold(game, 5.8, frame(0, -600, 800))
        self.assertEqual(game.step, 1)
        self.hold(game, 6.4, frame())
        self.hold(game, 7, frame(0, -600, 800))
        self.hold(game, 7.6, frame())
        self.assertTrue(self.hold(game, 8.2, frame(0, 600, 800)))

    def test_wrong_direction_requires_a_stable_hold(self):
        game = Directions(0)
        game.sequence = ["←", "↑", "↓"]
        self.hold(game, 4, frame())
        right = frame(600, 0, 800)
        for tick in (5, 5.1, 5.1, 5.9):
            self.assertFalse(game.sample(tick, right))
        self.assertFalse(game.failed)
        self.hold(game, 6, right)
        self.assertIn("1手目は←", game.failed)
