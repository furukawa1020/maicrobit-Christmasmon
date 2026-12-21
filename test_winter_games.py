from types import SimpleNamespace
import unittest

from santa_chat import SENSOR_GAMES


def frame(x=0, y=0, z=1000, light=170):
    return SimpleNamespace(x=x, y=y, z=z, light=light)


class WinterTests(unittest.TestCase):
    def test_morse(self):
        factory, match = SENSOR_GAMES["morse"]
        self.assertTrue(match("モールスゲーム"))
        g = factory(0)
        g.sample(0, frame())
        tick = 0
        for width in [7, 2, 2, 2, 7, 7, 7, 2, 2, 2]:
            for j in range(width+1):
                tick += 1
                done = g.sample(tick/10, frame(light=170 if j == width else 20))
            if tick == 8:
                self.assertEqual(g.received, "")
        self.assertTrue(done)
        self.assertEqual(g.received, "・・・ーーー・・・")

    def test_snow_catch(self):
        g = SENSOR_GAMES["catch_snow"][0](0)
        for i in range(26):
            self.assertFalse(g.sample(i/10, frame()))
        self.assertEqual(g.caught, 0)
        for i in range(26, 110):
            if g.sample(i/10, frame(g.lanes[g.turn]*520, z=850)):
                break
        self.assertTrue(g.done)
        self.assertEqual(g.caught, 3)

    def test_snowman(self):
        game = SENSOR_GAMES["snowman"][0]
        for support in (True, False):
            g = game(0)
            for i in range(140):
                x = round(-1200 * g.angle) if support else 0
                g.sample(i/20, frame(x))
            self.assertEqual(g.done, support)
            self.assertEqual(bool(g.failed), not support)

    def test_figure_eight(self):
        from math import cos, sin, radians
        for direction in (1, -1):
            g = SENSOR_GAMES["figure_eight"][0](0)
            for i, deg in enumerate(list(range(0, 721, 10)) + list(range(350, -1, -10))):
                a = radians(deg * direction)
                g.sample(i*.05, frame(600*cos(a), 600*sin(a), 800))
                if i < 73:
                    self.assertFalse(g.done)
            self.assertTrue(g.done)
            g = SENSOR_GAMES["figure_eight"][0](0)
            for i in range(50):
                self.assertFalse(g.sample(i*.03, frame((-1)**i * 600, z=800)))
            self.assertFalse(g.direction)

    def test_relay(self):
        for beats, expected in [((151, 159, 175, 183), True), ((151, 177, 185, 193), False)]:
            g = SENSOR_GAMES["relay"][0](0)
            for i in range(210):
                dark = any(0 <= i-b < 3 for b in (29, 39, 59, 69) + beats)
                g.sample(i*.05, frame(light=10 if dark else 180))
            self.assertEqual(g.done, expected)
            self.assertEqual(bool(g.failed), not expected)

    def test_vault(self):
        match = SENSOR_GAMES["vault"][1]
        self.assertTrue(match("ダイヤルゲーム"))
        self.assertTrue(match("キンコゲームを始めて！"))
        self.assertFalse(match("ダイヤルゲームを始めないで"))
        g = SENSOR_GAMES["vault"][0](0)
        i = 0
        g.sample(0, frame())
        for turns in (0, 2, 3, -4):
            for _ in range(abs(turns)*10):
                i += 1
                g.sample(i/20, frame(600 if turns > 0 else -600, z=800))
            for light in (10, 10, 170):
                i += 1
                g.sample(i/20, frame(light=light))
        self.assertTrue(g.done)
        self.assertEqual(g.index, 3)

    def test_cup(self):
        factory, match = SENSOR_GAMES["cup"]
        self.assertTrue(match("クリスマス大会を始めて"))
        g = factory(0)
        self.assertFalse(g.sample(0, frame()))
        self.assertIn("1/3", g.hint)
        for i in range(3):
            g.current.done = True
            self.assertEqual(g.sample(5*i+1, frame()), i == 2)
            if i < 2:
                self.assertFalse(g.sample(5*i+2, frame()))
                self.assertIsNone(g.current.last)
        self.assertTrue(g.sample(15, frame()))

    def test_splits(self):
        cup = SENSOR_GAMES["cup"][0](100)
        for now in (110, 119, 131):
            cup.current.done = True
            cup.sample(now, frame())
        self.assertEqual(cup.splits, [10, 7, 10])
        self.assertEqual(cup.elapsed, 31)
        self.assertIn("31.0秒", cup.success)
        cup.sample(137, frame())
        self.assertEqual(len(cup.splits), 3)

    def test_personal_best(self):
        from test_host import HostTests
        from unittest.mock import Mock
        t = HostTests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        c = t.chat
        c.request = Mock()
        for elapsed, best, label in ((30, 30, "初完走"), (35, 30, "+5.00秒"), (26, 26, "新記録")):
            g = c.sensor_game = SENSOR_GAMES["cup"][0](100-elapsed)
            g.current.done = True
            g.index = 2
            c.play_sensor_game(100)
            self.assertEqual(c.cup_best, best)
            self.assertIn(label, g.success)
        c.sensor_game = SENSOR_GAMES["cup"][0](100)
        c.play_sensor_game(210)
        self.assertEqual(c.cup_best, 26)
        t.do("clear")
        self.assertIsNone(c.cup_best)

    def test_curling(self):
        factory, match = SENSOR_GAMES["curling"]
        self.assertTrue(match("カーリングゲーム！"))
        self.assertFalse(match("カーリングゲームしないで"))
        for push in (5, 20, 32):
            game = factory(0)
            game.sample(0, frame())
            for i in range(1, 61):
                done = game.sample(i/20, frame(600, z=800) if i <= push else frame())
            self.assertEqual(done, push == 20)
            if done:
                self.assertAlmostEqual(game.distance, 100)
            else:
                self.assertTrue(game.failed)
        game = factory(0)
        game.sample(0, frame())
        game.sample(.2, frame(600, z=800))
        self.assertGreater(game.speed, 0)
        game.sample(1, frame())
        self.assertEqual(game.speed, 0)
