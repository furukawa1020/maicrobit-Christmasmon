"""Music transformations and MIDI encoding, without audio or a physical board."""

import csv
import unittest
from unittest.mock import Mock, patch

from score import accompaniment, arrange, csv_file, delta, events, midi_file, midi_parts, Note, original, phrase
from score_player import MidiPort, Preview, with_click
from score_practice import PracticeHistory, overlay, pitch_hint, pitch_match, rhythm_feedback


class FileTests(unittest.TestCase):
    def test_cues_carry_minutes_and_share_rounded_boundaries(self):
        from score import subtitle_file

        data = subtitle_file([Note(89996, 90001, 60, 0), Note(90001, 90020, 62, 1)], speed=150)
        self.assertEqual(data.count(b"00:01:00,001"), 2)
        self.assertIn(b"00:00:59,997", data)
        self.assertEqual(subtitle_file([]), b"")

    def test_csv_orders_voices_and_scales_shared_boundaries(self):
        notes = [Note(120, 300, 48, -1, 2), Note(121, 300, 61, 0, 1),
                 Note(120, 121, 61, 0), Note(121, 125, 63, 1)]
        data = csv_file(notes, speed=150)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(data.decode("utf-8-sig").splitlines()))
        self.assertEqual(rows[0], ["声部", "音名", "MIDI番号", "開始時刻（ms）", "長さ（ms）"])
        self.assertEqual(rows[1], ["主旋律", "ド♯4", "61", "80.000", "0.667"])
        self.assertEqual(rows[2], ["伴奏", "ド3", "48", "80.000", "120.000"])
        self.assertEqual(rows[3][3], "80.667")
        self.assertEqual(rows[4][:3], ["輪唱", "ド♯4", "61"])

    def test_multitrack_names_delays_and_channel_separation(self):
        lead = arrange(original([(2, 10, 60)]), canon=True)
        backing, _ = accompaniment(lead)
        data = midi_parts(lead + backing, speed=50)
        self.assertEqual(data[:14], bytes.fromhex("4d546864 00000006 0001 0004 01f4"))
        tracks = {}
        cursor = 14
        while cursor < len(data):
            self.assertEqual(data[cursor:cursor+4], b"MTrk")
            size = int.from_bytes(data[cursor+4:cursor+8], "big")
            track = data[cursor+8:cursor+8+size]
            self.assertEqual(track[:3], b"\x00\xff\x03")
            self.assertEqual(track[-4:], b"\x00\xff\x2f\x00")
            name_end = 4 + track[3]
            tracks[track[4:name_end]] = track[name_end:-4]
            cursor += 8 + size
        self.assertEqual(cursor, len(data))
        self.assertEqual(tracks[b"Tempo"], bytes.fromhex("00 ff5103 0f4240"))
        self.assertEqual(tracks[b"Melody"], bytes.fromhex("28 903c50 8148 803c00"))
        self.assertEqual(tracks[b"Canon"], bytes.fromhex("8810 913c40 8148 813c00"))
        self.assertTrue(tracks[b"Chords"].startswith(bytes.fromhex("28 923030")))
        self.assertEqual(midi_parts(lead[:1])[10:12], b"\x00\x02")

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
    def test_smooth_chords_reach_global_minimum_and_keep_rest_highlights(self):
        from itertools import product
        from score import inversions, voice_leading

        triads = [(48, 52, 55), (59, 62, 66), (49, 53, 56), (55, 59, 62)]
        def travel(chords):
            return sum(abs(a-b) for prev, cur in zip(chords, chords[1:]) for a, b in zip(prev, cur))

        actual = voice_leading(triads)
        self.assertEqual(travel(actual), min(map(travel, product(*map(inversions, triads)))))
        self.assertLess(travel(actual), travel(triads))
        for original_chord, new in zip(triads, actual):
            self.assertEqual({k%12 for k in original_chord}, {k%12 for k in new})
            self.assertTrue(43 <= new[0] < new[1] < new[2] <= 67)
        song = original([(0, 50, 60), (100, 50, 71)])
        chords, names = accompaniment(song, smooth=True)
        self.assertEqual(names, ["C", "休", "B"])
        self.assertEqual([n.source for n in chords], [-1]*3 + [-3]*3)
        broken, _ = accompaniment(song, smooth=True, arpeggio=True)
        self.assertEqual([n.key for n in broken[-4:]], [chords[i].key for i in (3, 4, 5, 4)])
        self.assertEqual(accompaniment([], smooth=True), ([], []))

    def test_phrase_retains_source_index_and_gaps(self):
        song = [(3, 5, 60), (8, 2, 59), (17, 3, 72)]
        self.assertEqual(phrase(song), original(song))
        self.assertEqual(phrase(song, (1, 2)), [Note(0, 40, 59, 1), Note(180, 240, 72, 2)])
        self.assertEqual(phrase(song, (2, 2)), [Note(0, 60, 72, 2)])


class PlaybackTests(unittest.TestCase):
    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_pause_silences_chord_and_restores_only_sustaining_voices(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        song = original([(0, 20, 60), (25, 10, 64)])
        chords, _ = accompaniment(song)
        player.play(song + chords)
        clock.return_value = .25
        player.toggle_pause()
        self.assertTrue(player.paused)
        self.assertFalse(player.active)
        root.after_cancel.assert_called_once()
        send = port.return_value.send
        self.assertEqual(sum(c.args[0][0] < 0x90 for c in send.call_args_list), 4)
        send.reset_mock()
        clock.return_value = 90.25
        player.toggle_pause()
        self.assertFalse(player.paused)
        self.assertEqual(player.active, {0, -1})
        self.assertEqual(send.call_count, 4)
        self.assertEqual(root.after.call_args.args[0], 150)
        player.stop()

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_resume_inside_loop_rest_skips_elapsed_notes(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        player.play(original([(0, 10, 60), (15, 5, 62)]), loop=True)
        clock.return_value = 1.05
        player.toggle_pause()
        port.return_value.send.reset_mock()
        clock.return_value = 12.0
        player.toggle_pause()
        port.return_value.send.assert_not_called()
        self.assertEqual(root.after.call_args.args[0], 50)
        player.stop()

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_resume_after_sleep_skips_expired_metronome_and_loop_notes(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        song = original([(i*2, 2, 60+i % 12) for i in range(36)])
        player.play(song, loop=True, click=True)
        send = port.return_value.send
        self.assertEqual(send.call_args.args[0][:2], bytes((0x99, 76)))
        send.reset_mock()
        # Three 3.44 s cycles and 3.38 s into the next pass, mid-note 35.
        clock.return_value = 13.7
        root.after.call_args.args[1]()
        self.assertEqual([c.args[0][:2] for c in send.call_args_list],
                         [bytes((0x89, 76)), bytes((0x90, 70))])
        self.assertEqual(player.active, {34})
        self.assertEqual(root.after.call_args.args[0], 20)
        player.stop()

    def test_metronome_is_preview_only_and_stops_with_the_phrase(self):
        song = original([(0, 26, 60)])
        baseline = midi_file(song)
        extended = with_click(song)
        clicks = [n for n in extended if n.channel == 9]
        self.assertEqual([n.start for n in clicks], [0, 500, 1000, 1500, 2000, 2500])
        self.assertEqual([n.key for n in clicks], [76, 77, 77, 77, 76, 77])
        self.assertEqual(extended[0].start, 2000)
        self.assertEqual(clicks[-1].end, extended[0].end)
        self.assertEqual(midi_file(song), baseline)
        self.assertEqual(with_click([]), [])

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_four_beat_count_in_follows_tempo_without_false_chord_highlights(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        player.play(original([(0, 5, 62)]), speed=50, click=True)
        self.assertFalse(player.active)
        self.assertEqual(port.return_value.send.call_args.args[0][:2], bytes((0x99, 76)))
        clock.return_value = 4
        root.after.call_args.args[1]()
        self.assertEqual(player.active, {0})
        self.assertEqual(root.after.call_args.args[0], 100)
        player.stop()

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_loop_releases_all_voices_and_skips_elapsed_cycles(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        score = arrange(original([(0, 50, 60)]), canon=True)
        player.play(score, loop=True)
        clock.return_value = 20.1
        root.after.call_args.args[1]()
        self.assertEqual([c.args[0][0] for c in port.return_value.send.call_args_list],
                         [0x90, 0x80, 0x90])
        self.assertEqual(root.after.call_args.args[0], 900)
        self.assertEqual(player.active, {0})
        player.stop()
        root.after_cancel.assert_called_once()
        port.return_value.close.assert_called_once()
        self.assertFalse(player.playing)
        self.assertFalse(player.active)

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_repeat_includes_leading_silence_each_time(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        player.play(original([(5, 5, 60)]), speed=50, loop=True)
        self.assertEqual(root.after.call_args.args[0], 200)
        clock.return_value = .4
        root.after.call_args.args[1]()
        self.assertEqual(root.after.call_args.args[0], 200)
        self.assertFalse(player.active)
        player.stop()

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_late_callback_releases_previous_note_and_skips_expired_notes(self, clock, port):
        root = Mock()
        player = Preview(root, Mock(), Mock())
        clock.return_value = 0
        player.play(original([(0, 2, 60), (2, 2, 61), (4, 2, 62), (6, 2, 60), (8, 2, 63)]))
        clock.return_value = .145
        root.after.call_args.args[1]()
        self.assertEqual(player.active, {3})
        self.assertEqual(root.after.call_args.args[0], 15)
        clock.return_value = 10
        root.after.call_args.args[1]()
        self.assertEqual([c.args[0][:2] for c in port.return_value.send.call_args_list],
                         [bytes((status, 60)) for status in (0x90, 0x80, 0x90, 0x80)])
        self.assertFalse(player.playing)

    @patch("score_player.sys.platform", "win32")
    @patch("score_player.ctypes.WinDLL", create=True)
    def test_windows_message_format_and_reset(self, dll):
        api = dll.return_value
        api.midiOutOpen.return_value = api.midiOutShortMsg.return_value = 0
        port = MidiPort()
        port.send(b"\x90\x3c\x50")
        api.midiOutShortMsg.assert_called_with(port.handle, 0x503c90)
        port.close()
        api.midiOutReset.assert_called_once_with(port.handle)
        api.midiOutClose.assert_called_once_with(port.handle)

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_schedule_against_elapsed_time(self, clock, port):
        root, changed, failed = Mock(), Mock(), Mock()
        player = Preview(root, changed, failed)
        clock.return_value = 0
        player.play(original([(0, 5, 60), (5, 10, 62)]))
        self.assertEqual(root.after.call_args.args[0], 100)
        self.assertEqual(player.active, {0})
        clock.return_value = .125  # Tk delivered this callback late
        root.after.call_args.args[1]()
        self.assertEqual(root.after.call_args.args[0], 175)
        self.assertEqual(player.active, {1})
        clock.return_value = .3
        root.after.call_args.args[1]()
        self.assertFalse(player.playing)
        port.return_value.close.assert_called_once()
        failed.assert_not_called()

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic", return_value=0)
    def test_tempo_changes_durations_and_not_notes(self, clock, port):
        notes = original([(0, 15, 67)])
        baseline = midi_file(notes)
        for speed, expected in ((50, 600), (75, 400), (100, 300), (125, 240), (150, 200)):
            root = Mock()
            player = Preview(root, Mock(), Mock())
            player.play(notes, speed)
            self.assertEqual(root.after.call_args.args[0], expected)
            data = midi_file(notes, speed)
            self.assertEqual(data[29:], baseline[29:])
            self.assertEqual(round(int.from_bytes(data[26:29], "big") * .0006), expected)
            player.stop()

    @patch("score_player.MidiPort")
    def test_stop_after_output_error(self, port):
        port.return_value.send.side_effect = OSError
        root, changed, failed = Mock(), Mock(), Mock()
        player = Preview(root, changed, failed)
        player.play(original([(0, 5, 60)]))
        self.assertFalse(player.playing)
        port.return_value.close.assert_called_once()
        failed.assert_called_once()
        root.after.assert_not_called()


class ArrangementTests(unittest.TestCase):
    def test_swing_moves_shared_boundaries_but_keeps_downbeats(self):
        song = [Note(0, 250, 60, 0), Note(250, 500, 62, 1), Note(500, 1000, 64, 2)]
        swung = arrange(song, swing=True)
        self.assertEqual([(n.start, n.end) for n in swung], [(0, 333), (333, 500), (500, 1000)])
        self.assertEqual(arrange(song), song)
        self.assertEqual(arrange(song, swing=True, canon=True)[4].start, 1333)
        self.assertNotEqual(midi_file(swung), midi_file(song))

    def test_swing_preserves_short_notes_after_reverse(self):
        song = original([(i, 1, 64) for i in range(250)])
        swung = arrange(song, swing=True, reverse=True)
        self.assertEqual(swung[-1].end, 5000)
        self.assertTrue(all(n.end > n.start for n in swung))
        self.assertTrue(all(a.end == b.start for a, b in zip(swung, swung[1:])))

    def test_canon_has_independent_midi_channels_for_overlapping_keys(self):
        score = arrange(original([(0, 75, 60)]), canon=True)
        self.assertEqual([e.tick for e in events(score)], [0, 1000, 1500, 2500])
        self.assertEqual(midi_file(score)[29:-4], bytes.fromhex(
            "00 903c50 8768 913c40 8374 803c00 8768 813c00"))

    def test_round_echoes_the_transformed_score(self):
        score = arrange(original([(0, 14, 60), (18, 12, 67)]), semitones=2, reverse=True,
                        grid=125, canon=True)
        for lead, echo in zip(score[:2], score[2:]):
            self.assertEqual(echo, lead._replace(start=lead.start+1000, end=lead.end+1000, channel=1))

    def test_quantization_keeps_dense_notes_and_allows_shifting_earlier(self):
        source = original([(12, 1, 60), (13, 1, 61), (14, 1, 62)])
        # Placing the first note at its nearest grid point would push both
        # followers much too late. The least-squares fit starts one cell earlier.
        result = arrange(source, grid=125)
        self.assertEqual([(n.start, n.end) for n in result], [(125, 250), (250, 375), (375, 500)])
        self.assertEqual(arrange(result, grid=125), result)
        self.assertEqual(arrange([], grid=250), [])

    def test_grid_handles_a_full_score_of_short_repeated_notes(self):
        source = original([(i, 1, 63) for i in range(36)])
        result = arrange(source, grid=250, reverse=True)
        self.assertEqual([n.source for n in result], list(reversed(range(36))))
        self.assertEqual([n.start for n in result], [i*250 for i in range(36)])
        self.assertTrue(all(n.end-n.start == 250 for n in result))

    def test_retrograde_reverses_gaps_without_changing_durations(self):
        score = original([(1, 2, 60), (6, 4, 62), (11, 3, 70)])
        backwards = arrange(score, reverse=True)
        self.assertEqual(backwards, [Note(20, 80, 70, 2), Note(100, 180, 62, 1),
                                     Note(240, 280, 60, 0)])
        self.assertEqual(arrange(backwards, reverse=True), score)
        self.assertEqual(arrange([], reverse=True), [])
        self.assertEqual(arrange(score[:1], reverse=True), score[:1])

    def test_shift_in_both_directions_without_clipping(self):
        score = original([(0, 6, 40), (12, 3, 84)])
        for step in (-12, -1, 0, 1, 12):
            result = arrange(score, semitones=step)
            self.assertEqual([n.key for n in result], [40+step, 84+step])
            self.assertEqual([n.start for n in result], [0, 240])
        self.assertEqual([n.key for n in score], [40, 84])


class AccompanimentTests(unittest.TestCase):
    def test_arpeggio_uses_major_and_minor_chord_tones(self):
        song = original([(0, 50, 60), (50, 20, 69), (70, 15, 72), (85, 15, 76)])
        backing, names = accompaniment(song, arpeggio=True)
        self.assertEqual(names, ["C", "Am"])
        self.assertEqual(names, accompaniment(song)[1])
        self.assertEqual([n.key for n in backing], [48, 52, 55, 52, 57, 60, 64, 60])
        self.assertEqual([n.source for n in backing], [-1]*4 + [-2]*4)
        self.assertTrue(all(n.channel == 2 and n.end-n.start == 250 for n in backing))

    def test_arpeggio_folds_overlapping_round_and_clips_internal_rests(self):
        song = [Note(40, 200, 60, 0), Note(600, 810, 60, 1), Note(100, 400, 60, 0, 1),
                Note(2400, 2480, 62, 2)]
        backing, names = accompaniment(song, arpeggio=True)
        self.assertEqual(names, ["C", "休", "D"])
        self.assertEqual([(n.start, n.end, n.key) for n in backing],
                         [(40, 290, 48), (290, 400, 52), (600, 790, 55), (790, 810, 52),
                          (2400, 2480, 50)])
        self.assertEqual(accompaniment([], arpeggio=True), ([], []))

    def test_minor_chord_and_silence(self):
        song = original([(4, 10, 69), (14, 15, 72), (29, 19, 76), (110, 10, 67)])
        chords, names = accompaniment(song)
        self.assertEqual(names, ["Am", "休", "G"])
        self.assertEqual([n.key for n in chords], [57, 60, 64, 55, 59, 62])
        self.assertTrue(all(n.channel == 2 for n in chords))
        self.assertEqual([(n.start, n.end) for n in chords], [(80, 960)]*3 + [(2200, 2400)]*3)
        self.assertEqual(accompaniment([]), ([], []))

    def test_duration_enhances_sustained_notes_over_passing_tones(self):
        song = original([(0, 1, 63), (1, 1, 66), (2, 1, 70), (3, 47, 60)])
        self.assertEqual(accompaniment(song)[1], ["Cm"])
        round_song = arrange(song, semitones=2, canon=True)
        self.assertEqual(accompaniment(round_song)[1], ["Dm", "Dm"])

    def test_sustained_note_is_split_at_two_beats(self):
        chords, names = accompaniment(original([(25, 50, 62)]))
        self.assertEqual(names, ["D", "D"])
        self.assertEqual([e.on for e in events(chords) if e.tick == 1000], [False]*3 + [True]*3)


class PracticeTests(unittest.TestCase):
    def test_history_counts_only_complete_attempts_with_intervals(self):
        history = PracticeHistory()
        song = self.tune([60, 62, 64])
        for phases, score in (((2, 0), song), ((1, 0), song), ((1, 3, 0), song), ((1, 2, 0), song[:1])):
            for phase in phases:
                history.observe(phase, song, score)
        self.assertEqual(history.summary(), "")
        for attempt in (song, self.tune([60, 62, 65])):
            for phase in (1, 1, 2, 2, 0, 0, 2, 0):
                history.observe(phase, song, attempt)
        self.assertEqual(history.count, 2)
        self.assertEqual(history.best, 100)
        self.assertEqual(history.difference, pitch_match(song, attempt)-100)

    def test_overlay_scales_gaps_and_key_despite_an_outlier(self):
        song = original([(4, 6, 60), (11, 4, 62), (19, 5, 64)])
        attempt = original([(2, 12, 65), (17, 7, 63), (32, 10, 69)])
        self.assertEqual(overlay(song, attempt), ((2, 12, 65), (16, 8, 67), (32, 10, 69)))
        partial = overlay(song, original([(5, 20, 64)]))
        self.assertEqual(partial[0], (5, 6, 64))
        self.assertEqual(overlay([], attempt), ())

    def test_pitch_hint_ignores_transposition_and_missing_notes(self):
        reference = self.tune([60, 61, 62])
        self.assertEqual(pitch_hint(reference, self.tune([65, 66, 67])), "")
        self.assertEqual(pitch_hint(reference, self.tune([60, 61])), "")
        self.assertEqual(pitch_hint(reference[:1], self.tune([70])), "")
        self.assertEqual(pitch_hint(reference, self.tune([70, 66, 67])), "1音目が5半音高い")
        self.assertEqual(pitch_hint(reference, self.tune([59, 59, 57])), "3音目が3半音低い")

    def test_tied_pitch_hint_anchors_to_first_note(self):
        reference = self.tune([64, 70])
        self.assertEqual(pitch_hint(reference, self.tune([64, 69])), "2音目が半音低い")
        self.assertEqual(pitch_hint(reference, self.tune([60, 68])), "2音目が2半音高い")

    def test_count_difference_reports_only_a_unique_transposed_gap(self):
        long = self.tune([60, 62, 65, 69])
        short = self.tune([67, 72, 76])
        self.assertIn("お手本の2音目が抜けたかも", rhythm_feedback(long, short))
        self.assertIn("今回の2音目が余分かも", rhythm_feedback(short, long))
        for melody, attempt in (([60, 62, 64], [62, 64]), ([60, 62, 62, 64], [60, 62, 64]),
                                ([60, 62], [60]), ([60, 62, 65], [60, 66]),
                                ([60, 62, 63, 65], [60, 65])):
            self.assertNotIn("かも", rhythm_feedback(self.tune(melody), self.tune(attempt)))

    def test_whole_tempo_and_leading_delay_do_not_affect_rhythm(self):
        song = original([(3, 10, 60), (18, 10, 62), (33, 15, 64)])
        slower = original([(1, 20, 50), (31, 20, 52), (61, 30, 54)])
        self.assertEqual(rhythm_feedback(song, slower), "リズム 100%")
        self.assertEqual(rhythm_feedback(slower, song), "リズム 100%")

    def test_early_release_in_attempt_milliseconds(self):
        song = original([(0, 10, 60), (15, 10, 62), (30, 15, 64)])
        shorter = original([(0, 10, 60), (15, 7, 62), (30, 15, 64)])
        self.assertIn("2音目の終わりが60ms早い", rhythm_feedback(song, shorter))
        self.assertIn("音数", rhythm_feedback(song, song[:1]))
        self.assertIn("音数", rhythm_feedback(song, []))

    def tune(self, keys):
        return original([(i*10, 8, key) for i, key in enumerate(keys)])

    def test_transposed_interval_sequence_scores_as_a_match(self):
        song = self.tune([60, 62, 65, 60])
        self.assertEqual(pitch_match(song, self.tune([67, 69, 72, 67])), 100)
        near = pitch_match(song, self.tune([60, 62, 65, 61]))
        distant = pitch_match(song, self.tune([60, 62, 65, 70]))
        self.assertLess(distant, near)
        self.assertLess(near, 100)
        self.assertIsNone(pitch_match(song, []))
        self.assertIsNone(pitch_match(song, song[:1]))

    def test_inserted_or_missing_intervals_can_realign(self):
        song = self.tune([60, 64, 60, 64, 60])
        extra = self.tune([60, 60, 64, 60, 64, 60])
        self.assertEqual(pitch_match(song, extra), 80)
        self.assertEqual(pitch_match(extra, song), 80)
        self.assertEqual(pitch_match(song, self.tune([64, 60, 64, 60, 64])), 50)


if __name__ == "__main__":
    unittest.main()
