"""Analyze synthetic output in memory without playing it."""

from io import BytesIO
import unittest
import wave

import numpy as np

from score import accompaniment, arrange, original
from score_wav import RATE, rehearsal_wav, render_wav


class WavTests(unittest.TestCase):
    def samples(self, song, speed=100):
        with wave.open(BytesIO(render_wav(song, speed)), "rb") as stream:
            self.assertEqual(stream.getnchannels(), 1)
            self.assertEqual(stream.getsampwidth(), 2)
            self.assertEqual(stream.getframerate(), RATE)
            return np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")

    def test_backing_preserves_the_leading_and_trailing_silence_without_lead(self):
        from score_wav import backing_wav
        lead, second, third = original([(0, 50, 60), (10, 10, 64), (30, 10, 67)])
        voices = [second._replace(channel=1), third._replace(channel=2)]
        expected = self.samples(voices, speed=50)
        with wave.open(BytesIO(backing_wav([lead, *voices], speed=50))) as stream:
            self.assertEqual(stream.getnchannels(), 1)
            self.assertEqual(stream.getnframes(), RATE*2)
            actual = np.frombuffer(stream.readframes(RATE*2), dtype="<i2")
        self.assertTrue(expected.any())
        np.testing.assert_array_equal(actual[:len(expected)], expected)
        self.assertFalse(actual[len(expected):].any())

    def test_count_in_uses_one_bar_then_identical_pcm_at_each_speed(self):
        from score import tempo
        from score_wav import counted_wav
        song = original([(2, 10, 60), (12, 10, 65)])
        for beats, speed in [(4, 100), (3, 133), (4, 50)]:
            with self.subTest(beats=beats, speed=speed):
                with wave.open(BytesIO(counted_wav(song, speed, beats=beats))) as stream:
                    samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
                step = RATE * tempo(speed) / 1_000_000
                for i in range(beats):
                    start = round(i*step)
                    click = samples[start:start+RATE//20]
                    self.assertGreater(abs(click).max(), 20000 if i == 0 else 14000)
                    self.assertLess(abs(click).max(), 22000 if i == 0 else 15000)
                    self.assertFalse(samples[start+len(click):round((i+1)*step)].any())
                np.testing.assert_array_equal(samples[round(beats*step):], self.samples(song, speed))

    def test_metronome_wav_has_downbeats_and_no_drift(self):
        from score import tempo
        from score_wav import metronome_wav
        for beats in (3, 4):
            speed = 137
            step = RATE*tempo(speed)/1_000_000
            song = original([(225, 23, 60)])
            with wave.open(BytesIO(metronome_wav(song, speed, beats=beats))) as stream:
                self.assertEqual(stream.getnframes(), len(self.samples(song, speed)))
                pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
            for i in range(9):
                start = round(i*step)
                click = pcm[start:start+RATE//20]
                self.assertEqual(np.argmax(abs(np.fft.rfft(click))) * 20, 880 if i % beats else 1320)
                self.assertFalse(pcm[start+RATE//20:round((i+1)*step)].any())

    def test_guide_wav_keeps_only_first_lead_and_all_backing(self):
        from score_wav import guide_wav
        lead = original([(5, 5, 60), (15, 5, 66), (45, 5, 72)])
        chord = lead[0]._replace(start=600, end=700, key=48, channel=2)
        with wave.open(BytesIO(guide_wav([chord] + lead[::-1]))) as stream:
            pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        self.assertEqual(len(pcm), RATE)
        self.assertFalse(pcm[:RATE//10].any())
        self.assertTrue(pcm[RATE//10:RATE//5].any())
        self.assertTrue(pcm[3*RATE//5:7*RATE//10].any())
        self.assertFalse(pcm[3*RATE//10:2*RATE//5].any())
        self.assertFalse(pcm[9*RATE//10:].any())

    def test_bell_wav_pitch_decay_and_partial(self):
        from score_wav import bell_wav
        song = original([(0, 25, 69)])
        with wave.open(BytesIO(bell_wav(song))) as stream:
            pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        self.assertEqual(len(pcm), RATE)
        self.assertEqual(int(pcm[-1]), 0)
        peak = abs(pcm).max()
        self.assertEqual(peak, 30000)
        self.assertTrue(0 < abs(pcm[RATE//2:]).max() < peak / 4)
        spectrum = abs(np.fft.rfft(pcm))
        self.assertEqual(np.argmax(spectrum), 440)
        self.assertGreater(spectrum[1214], spectrum[440] * .05)
        self.assertLess(spectrum[1320], spectrum[1214] * .1)

    def test_ladder_wav_gaps_tempo_and_pitch(self):
        from score_wav import ladder_wav
        song = original([(0, 50, 69)])
        for speed in (50, 113, 150):
            with wave.open(BytesIO(ladder_wav(song, speed))) as stream:
                pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
            cursor = 0
            previous = float("inf")
            for factor in (.8, .9, 1):
                expected = self.samples(song, speed*factor)
                self.assertLess(len(expected), previous)
                previous = len(expected)
                take = pcm[cursor:cursor+len(expected)]
                np.testing.assert_array_equal(take, expected)
                self.assertAlmostEqual(np.argmax(abs(np.fft.rfft(take))) * RATE/len(take), 440, delta=1)
                cursor += len(take)
                if factor < 1:
                    self.assertFalse(pcm[cursor:cursor+RATE].any())
                    cursor += RATE
            self.assertEqual(cursor, len(pcm))

    def test_pitch_and_duration_follow_transposition_and_speed(self):
        song = arrange(original([(0, 25, 57)]), semitones=12)
        samples = self.samples(song, speed=50)
        self.assertEqual(len(samples), RATE)
        self.assertEqual(np.argmax(abs(np.fft.rfft(samples))), 440)
        self.assertEqual((samples[0], samples[-1]), (0, 0))

    def test_rest_and_independent_attacks(self):
        samples = self.samples(original([(5, 5, 60), (15, 5, 67)]))
        self.assertFalse(samples[:RATE//10].any())
        self.assertFalse(samples[RATE//5:3*RATE//10].any())
        self.assertTrue(samples[RATE//10:RATE//5].any())
        self.assertTrue(samples[3*RATE//10:].any())
        self.assertEqual(len(self.samples([])), 0)

    def test_mixed_canon_and_chords_have_headroom(self):
        melody = arrange(original([(0, 100, 60)]), canon=True)
        chords, _ = accompaniment(melody)
        samples = self.samples(melody + chords)
        self.assertEqual(len(samples), 3*RATE)
        self.assertEqual(abs(samples.astype(int)).max(), 30000)
        self.assertTrue(samples[2*RATE:].any())
        self.assertFalse(np.array_equal(samples, self.samples(melody)))

    def test_rehearsal_stereo_keeps_independent_voices_and_relative_gain(self):
        melody = arrange(original([(0, 25, 60)]), canon=True)
        with wave.open(BytesIO(rehearsal_wav(melody, speed=50)), "rb") as stream:
            self.assertEqual(stream.getnchannels(), 2)
            self.assertEqual(stream.getsampwidth(), 2)
            self.assertEqual(stream.getnframes(), 3*RATE)
            frames = np.frombuffer(stream.readframes(3*RATE), dtype="<i2").reshape(-1, 2)
        self.assertFalse(frames[RATE:, 0].any())
        self.assertFalse(frames[:2*RATE, 1].any())
        self.assertEqual(abs(frames[:, 0]).max(), 30000)
        self.assertEqual(abs(frames[:, 1]).max(), 21000)

    def test_high_midi_note_does_not_alias_its_second_harmonic(self):
        samples = self.samples(original([(0, 50, 127)]))
        frequencies = abs(np.fft.rfft(samples))
        self.assertEqual(np.argmax(frequencies), 12544)
        self.assertLess(frequencies[19012], frequencies.max()/100)
