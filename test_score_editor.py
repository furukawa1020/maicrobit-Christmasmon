"""Test PC-only score edits in board frames."""

import unittest

from score_editor import Editor, lower_note, make_rest, merge_notes, raise_note, split_note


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

    def test_merge_fills_gaps_and_uses_total_voiced_time(self):
        self.assertIsNone(self.editor.apply(merge_notes, (1, 1)))
        self.editor.reset([(0, 1, 67), (1, 6, 60), (11, 10, 61), (21, 5, 60), (30, 3, 64)])
        self.assertEqual(self.editor.apply(merge_notes, (1, 3)), (1, 1))
        self.assertEqual(self.editor.notes, ((0, 1, 67), (1, 25, 60), (30, 3, 64)))
        self.editor.reset([(2, 3, 67), (8, 3, 60)])
        self.editor.apply(merge_notes, (0, 1))
        self.assertEqual(self.editor.notes, ((2, 9, 67),))

    def test_remove_range_without_moving_remaining_starts(self):
        self.assertIsNone(self.editor.apply(make_rest, (0, 2)))
        self.assertEqual(self.editor.apply(make_rest, (1, 1)), (None, None))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (19, 8, 67)))
        self.editor.reset(self.song)
        self.editor.apply(make_rest, (0, 1))
        self.assertEqual(self.editor.notes, ((19, 8, 67),))
        self.assertIsNone(self.editor.apply(make_rest, (0, 0)))

    def test_multiple_undo_redo_restore_before_and_after_selection(self):
        self.assertIsNone(self.editor.restore(False))
        self.editor.apply(split_note, (0, 0))
        split = self.editor.notes
        self.editor.apply(merge_notes, (1, 3))
        merged = self.editor.notes
        self.assertEqual(self.editor.restore(False), (1, 3))
        self.assertEqual(self.editor.notes, split)
        self.assertEqual(self.editor.restore(False), (0, 0))
        self.assertFalse(self.editor.modified)
        self.assertEqual(self.editor.restore(True), (1, 1))
        self.assertEqual(self.editor.restore(True), (1, 1))
        self.assertEqual(self.editor.notes, merged)

    def test_only_committed_edits_invalidate_redo(self):
        self.editor.apply(make_rest, (1, 2))
        self.editor.restore(False)
        self.editor.apply(make_rest, (0, 2))
        self.assertEqual(self.editor.restore(True), (None, None))
        self.editor.restore(False)
        self.editor.apply(raise_note, (2, 2))
        self.assertIsNone(self.editor.restore(True))
        self.editor.reset(self.song)
        self.assertIsNone(self.editor.restore(False))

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
