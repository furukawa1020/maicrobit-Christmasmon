"""Gesture games using synthetic accelerometer and light readings."""
from math import cos, radians, sin
from types import SimpleNamespace
import unittest

from santa_chat import SENSOR_GAMES


def sample(angle=0, radius=600, z=800, light=150):
    return SimpleNamespace(x=round(radius*cos(radians(angle))),
                           y=round(radius*sin(radians(angle))), z=z, light=light)


class HostGameTests(unittest.TestCase):
    def test_board_uses_generated_audio_instead_of_a_carol_command(self):
        from unittest.mock import Mock
        from santa_chat import Chat
        from concert import Performance
        c = Chat()
        c.board = Mock(songs=True)
        c.speak(b"wav", b"audio", Performance("手作りベル", (72, 72, 76, 81)))
        c.board.io.write.assert_not_called()
        c.board.send_voice.assert_called_once()
        self.assertTrue(c.live)
        self.assertIsNone(c.last_spoken)

    def test_bell_sequence_ignores_shake_and_held_positions(self):
        from concert import Performance
        from board import convert_voice
        from scipy.io import wavfile
        import io
        import numpy as np
        factory, match = SENSOR_GAMES["composer"]
        self.assertTrue(match("ベル作曲を始めて"))
        self.assertFalse(match("ベル作曲しないで"))
        g = factory(0)
        i = 0
        def hold(f):
            nonlocal i
            for _ in range(6):
                i += 1
                g.sample(i / 10, f)
        for angle in (180, -90, 0, 90):
            hold(sample(radius=0, z=1000))
            hold(sample(radius=1800))
            hold(sample(angle))
            hold(sample(angle))
        self.assertEqual(g.melody, (72, 76, 79, 81))
        wav = Performance("ベル", g.melody).render()
        self.assertTrue(0 < len(convert_voice(wav)) <= 98304)
        rate, audio = wavfile.read(io.BytesIO(wav))
        self.assertEqual(rate, 24000)
        for i, key in enumerate(g.melody):
            block = audio[i*12000:i*12000+9600]
            hz = np.argmax(abs(np.fft.rfft(block))) * rate / len(block)
            self.assertAlmostEqual(hz, 440 * 2**((key-69)/12), delta=2)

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
