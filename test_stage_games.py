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

    def test_delivery_needs_tilt_before_shade(self):
        factory, matches = SENSOR_GAMES["delivery"]
        self.assertTrue(matches("プレゼント配達ゲームをやろう"))
        self.assertFalse(matches("配達ゲームって何？"))
        g = factory(0)
        g.direction = "→"
        side = frame(600, 0, 800)
        dark = frame(600, 0, 800, 20)
        self.hold(g, 0, frame(light=20))
        self.assertEqual(g.phase, "start")
        self.hold(g, .6, frame())
        self.hold(g, 1.2, dark)
        self.assertEqual(g.phase, "tilt")
        self.hold(g, 1.8, side)
        self.assertEqual(g.phase, "cover")
        self.hold(g, 2.4, frame(light=20))
        self.assertEqual(g.phase, "tilt")
        self.hold(g, 3, side)
        self.hold(g, 3.6, dark)
        self.hold(g, 4.2, frame(light=20))
        self.assertEqual(g.phase, "return")
        self.assertTrue(self.hold(g, 4.8, frame()))

    def test_delivery_recalibrates_after_disconnect(self):
        g = SENSOR_GAMES["delivery"][0](0)
        self.hold(g, 0, frame())
        self.assertEqual(g.phase, "tilt")
        g.sample(2, frame(light=10))
        self.assertEqual(g.phase, "start")

    def test_body_clock_measures_pose_onsets_and_hides_countdown(self):
        factory, matches = SENSOR_GAMES["body_clock"]
        self.assertTrue(matches("サンタもん、３秒ゲーム！"))
        self.assertTrue(matches("三秒ゲームを始めて"))
        self.assertFalse(matches("3秒ゲームをやめよう"))
        for duration, success in ((2.5, False), (2.65, True), (3.0, True), (3.35, True), (4, False)):
            game = factory(0)
            self.hold(game, 0, frame())
            vertical = frame(0, 1000, 0)
            for i in range(round(duration * 20)):
                game.sample(.6 + i * .05, vertical)
            self.assertEqual(self.hold(game, .6 + duration, frame()), success)
            self.assertIn(f"{duration:.2f}秒", game.success or game.failed)
            self.assertTrue(game.hide_remaining_time)

    def test_body_clock_does_not_measure_a_gap(self):
        game = SENSOR_GAMES["body_clock"][0](0)
        self.hold(game, 0, frame())
        self.hold(game, .6, frame(1000, 0, 0))
        self.assertIsNotNone(game.started)
        self.assertFalse(self.hold(game, 3.6, frame()))
        self.assertEqual(game.failed, "")
        self.assertIsNone(game.started)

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
