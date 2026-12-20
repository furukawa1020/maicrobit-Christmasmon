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

    def test_drum_reproduces_uneven_intervals_without_duplicate_hits(self):
        import io
        import numpy as np
        from scipy.io import wavfile
        from concert import Performance
        from board import convert_voice
        factory, match = SENSOR_GAMES["light_drums"]
        self.assertTrue(match("光のドラムを始めて"))
        self.assertFalse(match("光のドラムをやめて"))
        g = factory(0)
        beats = (100, 140, 215, 270)
        for i in range(271):
            light = 150
            if any(0 <= i-b < 20 for b in beats):
                # Each new beat starts below the threshold, then flickers
                # inside the hysteresis band without releasing the sensor.
                light = 10 if i in beats or i % 3 else 65
            g.sample(i/100, sample(light=light))
        self.assertTrue(g.success)
        wav = Performance("光のドラム", (), hits=g.offsets).render()
        self.assertTrue(0 < len(convert_voice(wav)) <= 98304)
        rate, pcm = wavfile.read(io.BytesIO(wav))
        for beat in beats:
            at = round((beat-100)*rate/100)
            self.assertGreater(abs(pcm[at:at+480]).max(), 12000)
            if at:
                self.assertFalse(np.any(pcm[at-450:at]))

    def test_drum_rejects_dark_start_bounce_and_long_gaps(self):
        g = SENSOR_GAMES["light_drums"][0](0)
        for i in range(21):
            g.sample(i/10, sample(light=10 if i < 10 else 150))
        self.assertFalse(g.hits)
        for t, light in [(2.1, 10), (2.2, 150), (2.25, 10), (2.33, 55), (2.55, 10)]:
            g.sample(t, sample(light=light))
        self.assertEqual(g.hits, [2.1])
        g.sample(3.5, sample(light=10))
        self.assertIsNone(g.bright)
        self.assertFalse(g.hits)
        for i in range(50):
            g.sample(4+i/10, sample(light=10 if i == 10 else 150))
        self.assertFalse(g.hits)
        self.assertFalse(g.success)

    def test_slalom_braking_and_four_gates(self):
        factory, match = SENSOR_GAMES["slalom"]
        self.assertTrue(match("スラロームゲームを始めて！"))
        self.assertFalse(match("スラロームゲームしないで"))
        flat = sample(radius=0, z=1000)
        for period in (.02, .05, .1):
            g = factory(0)
            tick = 0
            g.sample(0, flat)
            for i, duration in enumerate((-.6, 1., -.8, 1.)):
                for _ in range(round(abs(duration) / period)):
                    tick += 1
                    self.assertFalse(g.sample(tick * period, sample(180 if duration < 0 else 0)))
                for _ in range(round(1 / period)):
                    tick += 1
                    done = g.sample(tick * period, flat)
                self.assertEqual(g.passed, i+1)
                self.assertEqual(done, i == 3)
            self.assertTrue(g.sample(20, flat))

    def test_slalom_overshoot_gap_and_shake(self):
        factory, _ = SENSOR_GAMES["slalom"]
        g = factory(0)
        for i in range(60):
            g.sample(i * .02, sample(180))
        self.assertEqual(g.passed, 0)
        self.assertIn("右へ", g.hint)
        self.assertEqual(g.position, -1)
        flat = sample(radius=0, z=1000)
        g.sample(2, flat)
        self.assertEqual(g.speed, 0)
        g.position = g.gates[0]
        for t in (2.1, 2.1, 2.3, 3, 3.2, 3.3):
            self.assertFalse(g.sample(t, flat))
        self.assertFalse(g.sample(3.4, sample(radius=1700)))
        self.assertFalse(g.sample(3.6, flat))
        self.assertEqual(g.passed, 0)
        self.assertIn("●", g.hint)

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
