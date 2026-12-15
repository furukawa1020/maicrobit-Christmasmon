"""Test PC-only score edits in board frames."""

import unittest

from score_editor import Editor, lower_note, raise_note, split_note


class EditTests(unittest.TestCase):
    def setUp(self):
        self.editor = Editor()
        self.song = [(1, 4, 60), (8, 11, 63), (19, 8, 67)]
        self.editor.reset(self.song)

    def test_split_preserves_odd_frames_and_neighbors(self):
        self.assertIsNone(self.editor.apply(split_note, (1, 2)))
        self.assertEqual(self.editor.apply(split_note, (1, 1)), (2, 2))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 5, 63), (13, 6, 63), (19, 8, 67)))
        self.editor.reset([(1, 2, 64)])
        self.editor.apply(split_note, (0, 0))
        self.assertEqual(self.editor.notes, ((1, 1, 64), (2, 1, 64)))
        self.assertIsNone(self.editor.apply(split_note, (0, 0)))

    def test_shift_selected_region_and_restore(self):
        self.assertIsNone(self.editor.apply(raise_note, None))
        self.assertEqual(self.editor.apply(lower_note, (1, 2)), (1, 2))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 11, 62), (19, 8, 66)))
        self.assertTrue(self.editor.modified)
        self.editor.apply(raise_note, (1, 2))
        self.assertFalse(self.editor.modified)
        self.assertEqual(self.editor.notes, tuple(self.song))

    def test_boundaries_allow_an_octave_for_transpose(self):
        self.editor.reset([(0, 1, 12), (1, 1, 115)])
        for operation in (raise_note, lower_note):
            self.assertIsNone(self.editor.apply(operation, (0, 1)))
            self.assertFalse(self.editor.modified)
