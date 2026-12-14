"""Music transformations and MIDI encoding, without audio or a physical board."""

import unittest

from score import delta, midi_file, original, phrase


class FileTests(unittest.TestCase):
    def test_midi_with_repeated_key_and_rests(self):
        result = midi_file(original([(2, 10, 60), (12, 1, 60), (15, 2, 69)]))
        self.assertEqual(result[:18], bytes.fromhex("4d546864 00000006 0000 0001 01f4 4d54726b"))
        self.assertEqual(int.from_bytes(result[18:22], "big"), len(result)-22)
        self.assertEqual(result[22:], bytes.fromhex(
            "00 ff5103 07a120 "
            "28 903c50 8148 803c00 00 903c50 14 803c00 28 904550 28 804500 "
            "00 ff2f00"))

    def test_variable_length_boundaries(self):
        self.assertEqual(delta(127), b"\x7f")
        self.assertEqual(delta(128), b"\x81\x00")
        self.assertEqual(delta(16384), b"\x81\x80\x00")


class PhraseTests(unittest.TestCase):
    def test_phrase_retains_source_index_and_gaps(self):
        song = [(3, 5, 60), (8, 2, 59), (17, 3, 72)]
        self.assertEqual(phrase(song), original(song))
        self.assertEqual(phrase(song, (1, 2)), [(0, 40, 59, 1), (180, 240, 72, 2)])
        self.assertEqual(phrase(song, (2, 2)), [(0, 60, 72, 2)])


if __name__ == "__main__":
    unittest.main()
