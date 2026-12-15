"""実機をつながず、USBフレームと時刻を指定してゲームを検証する。"""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from live_games import MagneticGame, ReactionGame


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


class ReactionGameTests(unittest.TestCase):
    def setUp(self):
        wait = patch("live_games.random.uniform", return_value=1.5)
        self.wait = wait.start()
        self.addCleanup(wait.stop)
        self.game = ReactionGame(10)

    def sample(self, seconds, light=100):
        return self.game.sample(10 + seconds, SimpleNamespace(light=light))

    def ready(self):
        for i in range(4):
            self.assertFalse(self.sample(i * .26))
        self.wait.assert_called_once_with(1.5, 3.5)
        self.assertIn("まだ", self.game.hint)

    def test_unstable_or_dim_input_never_starts_the_random_wait(self):
        for i in range(8):
            self.assertFalse(self.sample(i * .26, 50))
        for i in range(8, 16):
            self.assertFalse(self.sample(i * .26, 90 if i % 2 else 150))
        self.assertIn("明るい", self.game.hint)
        self.wait.assert_not_called()
        self.assertFalse(self.game.failed)

    def test_shadow_before_cue_is_a_false_start(self):
        self.ready()
        self.assertFalse(self.sample(1.04, 30))
        self.assertIn("フライング", self.game.failed)
        self.assertFalse(self.sample(3.0, 20))

    def test_shadow_in_first_frame_after_wait_is_not_a_response_to_the_cue(self):
        self.ready()
        for i in range(4, 9):
            self.assertFalse(self.sample(i * .26))
        # The random wait ends at 2.28 but the cue has not been shown yet.
        self.assertFalse(self.sample(2.34, 0))
        self.assertIn("フライング", self.game.failed)

    def test_estimate_starts_at_the_actual_cue_and_ignores_duplicate_frames(self):
        self.ready()
        for i in range(4, 9):
            self.assertFalse(self.sample(i * .26))
        self.assertFalse(self.sample(2.50))
        self.assertIn("今だ", self.game.hint)
        self.assertFalse(self.sample(2.50, 0))
        self.assertFalse(self.sample(2.76, 65))
        self.assertTrue(self.sample(3.02, 30))
        self.assertIn("約0.5秒", self.game.success)
        self.assertTrue(self.sample(3.28, 0))
        self.assertIn("約0.5秒", self.game.success)
        self.assertFalse(self.game.failed)

    def test_link_gap_discards_the_cue_and_recalibrates(self):
        self.ready()
        for i in range(4, 10):
            self.assertFalse(self.sample(i * .26))
        self.assertIn("今だ", self.game.hint)
        self.assertFalse(self.sample(3.2, 0))
        self.assertIn("明るい", self.game.hint)
        for i in range(4):
            self.assertFalse(self.sample(3.46 + .26 * i, 130))
        self.assertIn("まだ", self.game.hint)
        self.assertEqual(self.wait.call_count, 2)
        self.assertFalse(self.game.failed)
