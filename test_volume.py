"""Check the micro:bit speaker curve with decoded clips and USB replies."""

import unittest
import numpy as np

from board import convert_voice
from build import CLIPS, INDEX, ROOT, STEPS, encode, make_clip, speaker_duty


def decode(packed):
    # Mirror the integer rounding in santa.c, including saturation.
    pcm = bytearray()
    predictor = index = 0
    for pair in packed:
        for code in (pair & 15, pair >> 4):
            delta = (2 * (code & 7) + 1) * STEPS[index] >> 3
            predictor = min(65535, max(0, predictor + (-delta if code & 8 else delta)))
            index = min(88, max(0, index + INDEX[code & 7]))
            pcm.append(predictor >> 8)
    return np.frombuffer(pcm, np.uint8)


def levels(pcm):
    original = pcm.astype(float) - 128
    boosted = speaker_duty()[pcm] - 128
    db = 10 * np.log10(np.mean(boosted ** 2) / np.mean(original ** 2))
    return db, np.mean(abs(boosted) == 128)


class VolumeTests(unittest.TestCase):
    def test_full_scale_and_ramps(self):
        duty = speaker_duty()
        self.assertEqual(tuple(duty[[0, 128, 255]]), (0, 128, 256))
        self.assertTrue(np.all((0 <= np.diff(duty)) & (np.diff(duty) <= 4)))
        np.testing.assert_array_equal(duty[1:] + duty[:0:-1], 256)

    def check_volume(self, pcm):
        gain, rails = levels(pcm)
        self.assertGreater(gain, 5.0)
        self.assertLess(rails, .01)

    def test_flash(self):
        for clip in CLIPS:
            with self.subTest(clip=clip):
                pcm = make_clip(clip)
                self.check_volume(decode(encode(pcm))[256:len(pcm)-256])

    def test_usb(self):
        pcm = convert_voice((ROOT / "voices/hello.wav").read_bytes())
        self.assertEqual(len(pcm) % 1024, 0)
        self.check_volume(np.frombuffer(pcm.rstrip(b"\x00")[128:-127], np.uint8))


if __name__ == "__main__":
    unittest.main()
