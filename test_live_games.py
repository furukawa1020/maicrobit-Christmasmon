"""実機をつながず、USBフレームと時刻を指定してゲームを検証する。"""

from types import SimpleNamespace
import unittest

from live_games import MagneticGame


class MagneticGameTests(unittest.TestCase):
    def setUp(self):
        self.game = MagneticGame(10)

    def sample(self, seconds, field):
        return self.game.sample(10 + seconds, SimpleNamespace(flags=33, mag=field))

    def calibrate(self):
        for i, value in enumerate((49, 50, 51, 50)):
            self.assertFalse(self.sample(.26 * i, value))
        self.assertEqual(self.game.reference, 50)
        self.assertIn("探そう", self.game.hint)

    def test_unavailable_sensor_does_not_use_stale_axes(self):
        self.assertFalse(self.game.sample(10, SimpleNamespace(flags=1)))
        self.assertIn("磁場", self.game.failed)
        self.assertFalse(self.sample(.26, 120))

    def test_calibration_requires_stability_and_real_elapsed_time(self):
        self.assertGreater(self.game.deadline, 10)
        for i in range(100):
            self.assertFalse(self.sample(i * .002, 50))
        for t, value in ((.26, 54), (.52, 58), (.78, 62), (1.04, 66)):
            self.assertFalse(self.sample(t, value))
        self.assertIn("基準", self.game.hint)
        self.assertIsNone(self.game.reference)

    def test_single_spikes_and_opposite_directions_do_not_accumulate(self):
        self.calibrate()
        for t, value in ((1.04, 100), (1.30, 50), (1.56, 69), (1.82, 70),
                         (2.08, 80), (2.34, 30), (2.60, 28)):
            self.assertFalse(self.sample(t, value))
        self.assertIn("反応", self.game.hint)
        self.assertTrue(self.sample(2.86, 25))
        self.assertIn("25 µT", self.game.success)
        self.assertFalse(self.game.failed)
        # Chat can wait for an active utterance to end before awarding the song.
        self.assertTrue(self.sample(3.12, 50))

    def test_gap_requires_a_new_baseline_before_sustained_increase(self):
        self.calibrate()
        self.assertFalse(self.sample(1.04, 80))
        self.assertFalse(self.sample(1.30, 80))
        self.assertFalse(self.sample(2.1, 80))
        self.assertIsNone(self.game.reference)
        for i in range(1, 4):
            self.assertFalse(self.sample(2.1 + .26 * i, 80))
        self.assertEqual(self.game.reference, 80)
        self.assertFalse(self.sample(3.14, 100))
        self.assertFalse(self.sample(3.40, 100))
        self.assertTrue(self.sample(3.66, 100))
