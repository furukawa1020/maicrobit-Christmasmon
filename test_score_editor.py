"""Test PC-only score edits in board frames."""

import unittest

from score_scales import Scale, SCALES, suggest

from score_editor import (Editor, correct_octaves, double_speed, duplicate, earlier, half_speed,
                          invert, later, legato, lengthen, lower_note, make_rest, merge_notes,
                          raise_note, remove_phrase, shorten, smooth_outliers, split_note,
                          split_triplet, staccato)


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

    def test_triplets_keep_total_duration_for_all_frame_counts(self):
        self.assertIsNone(self.editor.apply(split_triplet, (0, 1)))
        for duration in range(1, 251):
            self.editor.reset([(250-duration, duration, 65)])
            selected = self.editor.apply(split_triplet, (0, 0))
            if duration < 3:
                self.assertIsNone(selected)
                self.assertFalse(self.editor.undo)
                continue
            self.assertEqual(selected, (0, 2))
            parts = self.editor.notes
            self.assertEqual(len(parts), 3)
            self.assertEqual(parts[0][0], 250-duration)
            self.assertEqual(sum(parts[-1][:2]), 250)
            self.assertTrue(all(key == 65 and d >= 1 for _, d, key in parts))
            self.assertTrue(all(a+d == b for (a, d, _), (b, _, _) in zip(parts, parts[1:])))
            lengths = [part[1] for part in parts]
            self.assertLessEqual(max(lengths)-min(lengths), 1)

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

    def test_remove_phrase_closes_only_selected_time_and_clears_selection(self):
        original = ((0, 5, 60), (7, 3, 61), (12, 4, 62), (19, 3, 63), (24, 5, 65))
        self.editor.reset(original)
        self.assertIsNone(self.editor.apply(remove_phrase, (0, 4)))
        self.assertEqual(self.editor.apply(remove_phrase, (1, 2)), (None, None))
        self.assertEqual(self.editor.notes, ((0, 5, 60), (10, 3, 63), (15, 5, 65)))
        self.assertEqual(self.editor.restore(False), (1, 2))
        self.assertEqual(self.editor.notes, original)
        self.editor.apply(remove_phrase, (0, 3))
        self.assertEqual(self.editor.notes, ((2, 5, 65),))
        self.assertIsNone(self.editor.apply(remove_phrase, (0, 0)))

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

    def test_full_scale_suggestions_in_all_keys(self):
        self.assertEqual(len(SCALES), 24)
        for scale in SCALES:
            keys = [48+scale.tonic+d for d in (*scale.degrees, 12)]
            notes = [(i*10, 10, key) for i, key in enumerate(keys)]
            self.assertEqual(suggest(notes), scale)
            for key in range(12, 116):
                nearest = scale.nearest(key)
                self.assertIn((nearest-scale.tonic) % 12, scale.degrees)
                self.assertLessEqual(abs(key-nearest), 1)
                self.assertTrue(12 <= nearest <= 115)

    def test_scale_correction_only_records_actual_changes(self):
        operation = Scale(0, False).correct
        self.assertEqual(self.editor.apply(operation, None, all_if_empty=True), (None, None))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 11, 64), (19, 8, 67)))
        self.assertIsNone(self.editor.apply(operation, (1, 2)))
        self.assertEqual(self.editor.restore(False), (None, None))
        self.assertFalse(self.editor.modified)

    def test_insert_bounds_overlap_end_and_history(self):
        for frame, key in ((-1, 60), (250, 60), (0, 11), (2, 80), (1, 60), (8, 116)):
            self.assertIsNone(self.editor.insert(frame, key, None))
        self.assertFalse(self.editor.undo)
        self.assertEqual(self.editor.insert(249, 65, (1, 2)), (3, 3))
        self.assertEqual(self.editor.notes[-1], (249, 1, 65))
        self.assertEqual(self.editor.restore(False), (1, 2))
        self.assertEqual(self.editor.insert(0, 61, None), (0, 0))
        self.assertEqual(self.editor.notes[0], (0, 1, 61))

    def test_move_checks_both_neighbors_and_score_ends(self):
        self.assertIsNone(self.editor.apply(later, (1, 1)))
        self.assertIsNone(self.editor.apply(earlier, (2, 2)))
        self.assertEqual(self.editor.apply(earlier, (0, 1)), (0, 1))
        self.assertEqual(self.editor.notes[:2], ((0, 4, 60), (7, 11, 63)))
        self.assertIsNone(self.editor.apply(earlier, (0, 1)))
        self.editor.reset([(235, 15, 60)])
        self.assertIsNone(self.editor.apply(later, (0, 0)))

    def test_resize_changes_only_end_and_rejects_multiple_notes(self):
        self.assertIsNone(self.editor.apply(lengthen, (0, 1)))
        self.assertIsNone(self.editor.apply(lengthen, (1, 1)))
        self.assertEqual(self.editor.apply(shorten, (1, 1)), (1, 1))
        self.assertEqual(self.editor.notes[1], (8, 10, 63))
        self.editor.apply(lengthen, (1, 1))
        self.assertFalse(self.editor.modified)
        self.editor.reset([(249, 1, 65)])
        self.assertIsNone(self.editor.apply(lengthen, (0, 0)))
        self.assertIsNone(self.editor.apply(shorten, (0, 0)))

    def test_legato_keeps_last_release_and_staccato_never_erases_notes(self):
        self.assertIsNone(self.editor.apply(legato, (1, 2)))
        self.assertEqual(self.editor.apply(legato, (0, 1)), (0, 1))
        self.assertEqual(self.editor.notes, ((1, 7, 60), (8, 11, 63), (19, 8, 67)))
        self.assertIsNone(self.editor.apply(legato, (0, 2)))
        self.editor.restore(False)
        self.assertEqual(self.editor.apply(staccato, (1, 2)), (1, 2))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 6, 63), (19, 4, 67)))
        self.editor.restore(False)
        self.assertFalse(self.editor.modified)
        self.editor.reset([(0, 1, 60), (2, 2, 62)])
        self.assertIsNone(self.editor.apply(staccato, (0, 0)))
        self.editor.apply(staccato, (0, 1))
        self.assertEqual(self.editor.notes, ((0, 1, 60), (2, 1, 62)))

    def test_inversion_uses_selected_anchor_and_rejects_unsafe_keys(self):
        self.assertEqual(self.editor.apply(invert, (1, 2)), (1, 2))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 11, 63), (19, 8, 59)))
        self.editor.apply(invert, (1, 2))
        self.assertFalse(self.editor.modified)
        for pair in ((12, 13), (115, 114), (60, 60)):
            self.editor.reset([(0, 5, pair[0]), (10, 3, pair[1])])
            self.assertIsNone(self.editor.apply(invert, (0, 1)))
            self.assertFalse(self.editor.undo)

    def test_stretch_scales_internal_rests_but_keeps_tail_gap(self):
        original = ((0, 2, 60), (5, 3, 64), (10, 4, 67), (16, 4, 70))
        self.editor.reset(original)
        self.assertEqual(self.editor.apply(half_speed, (1, 2)), (1, 2))
        self.assertEqual(self.editor.notes, ((0, 2, 60), (5, 6, 64), (15, 8, 67), (25, 4, 70)))
        self.editor.apply(double_speed, (1, 2))
        self.assertEqual(self.editor.notes, original)
        self.editor.apply(double_speed, (1, 2))
        self.assertEqual(self.editor.notes, ((0, 2, 60), (5, 2, 64), (8, 2, 67), (12, 4, 70)))
        self.assertEqual(self.editor.restore(False), (1, 2))
        self.assertEqual(self.editor.notes, original)

    def test_stretch_prevents_lost_notes_and_tail_overflow(self):
        self.editor.reset([(0, 1, 60), (1, 1, 62), (246, 2, 64)])
        self.assertIsNone(self.editor.apply(double_speed, (0, 1)))
        self.assertIsNone(self.editor.apply(double_speed, (0, 0)))
        self.assertFalse(self.editor.undo)
        self.editor.apply(half_speed, (0, 1))
        self.assertEqual(self.editor.notes[-1], (248, 2, 64))
        self.assertIsNone(self.editor.apply(half_speed, (0, 0)))

    def test_duplicate_shifts_tail_and_preserves_gaps(self):
        self.assertEqual(self.editor.apply(duplicate, (0, 1)), (2, 3))
        self.assertEqual(self.editor.notes, ((1, 4, 60), (8, 11, 63), (19, 4, 60),
                                             (26, 11, 63), (37, 8, 67)))
        self.assertEqual(self.editor.restore(False), (0, 1))
        self.editor.reset([(10, 5, 60), (240, 5, 62)])
        self.assertEqual(self.editor.apply(duplicate, (0, 0)), (1, 1))
        self.assertEqual(self.editor.notes[-1], (245, 5, 62))
        self.assertIsNone(self.editor.apply(duplicate, (0, 0)))

    def test_smooth_shared_neighbors_and_respect_selection(self):
        notes = ((1, 10, 60), (11, 5, 64), (16, 10, 60), (26, 4, 61), (30, 10, 60))
        self.editor.reset(notes)
        self.assertIsNone(self.editor.apply(smooth_outliers, (1, 3)))
        self.assertEqual(self.editor.apply(smooth_outliers, (2, 4)), (2, 2))
        self.assertEqual(self.editor.notes, notes[:2] + ((16, 24, 60),))
        self.assertEqual(self.editor.restore(False), (2, 4))
        self.assertEqual(self.editor.apply(smooth_outliers, None, all_if_empty=True), (None, None))
        self.assertEqual(self.editor.notes, ((1, 39, 60),))

    def test_smoothing_preserves_repeats_gaps_and_longer_notes(self):
        for middle, right in (((10, 5, 60), (15, 10, 60)), ((10, 5, 62), (15, 10, 64)),
                              ((10, 6, 62), (16, 10, 60)), ((10, 5, 62), (15, 9, 60)),
                              ((10, 5, 62), (16, 10, 60)), ((11, 5, 62), (16, 10, 60))):
            self.editor.reset([(0, 10, 60), middle, right])
            self.assertIsNone(self.editor.apply(smooth_outliers, (0, 2)))
            self.assertFalse(self.editor.undo)

    def test_octave_outliers_only_with_supporting_neighbors(self):
        self.editor.reset([(i*5, 4, key) for i, key in enumerate([60, 73, 62, 62, 49, 60])])
        self.editor.apply(correct_octaves, None, all_if_empty=True)
        self.assertEqual([n[2] for n in self.editor.notes], [60, 61, 62, 62, 61, 60])
        self.editor.restore(False)
        self.editor.apply(correct_octaves, (1, 1))
        self.assertEqual([n[2] for n in self.editor.notes], [60, 61, 62, 62, 49, 60])
        for keys in ([72, 60, 60], [60, 72, 72, 60], [60, 72, 60, 72], [60, 67, 60]):
            self.editor.reset([(i*5, 4, key) for i, key in enumerate(keys)])
            self.assertIsNone(self.editor.apply(correct_octaves, None, all_if_empty=True))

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
