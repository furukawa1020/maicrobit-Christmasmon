"""Synthetic board telemetry only. All Tk windows stay withdrawn."""

from queue import Queue
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import ANY, patch

from melody_view import name, pitch
from panel import _Panel


class PitchTests(unittest.TestCase):
    def test_input_and_playback(self):
        self.assertEqual(name(60), "ド4")
        self.assertEqual(pitch(dict(phase=1, hz=441)), (69, 441))
        self.assertEqual(pitch(dict(phase=1, hz=0)), (None, 0))
        song = dict(phase=2, shift=12, notes=[(0, 5, 57), (8, 6, 68)])
        self.assertEqual(pitch(dict(song, frame=4)), (69, 440))
        self.assertEqual(pitch(dict(song, frame=5)), (None, 0))
        self.assertEqual(pitch(dict(song, frame=8)), (75, 622))


class ViewerTests(unittest.TestCase):
    def setUp(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        root.withdraw()
        self.addCleanup(root.destroy)
        self.commands = Queue()
        with patch.object(_Panel, "poll"):
            self.panel = _Panel(root, Queue(), self.commands)
        self.view = self.panel.melody
        self.data = dict(port="TEST", mimic=True, mic=False, has_score=False)
        original = tk.Toplevel

        def hidden(*args, **kwargs):
            window = original(*args, **kwargs)
            window.withdraw()
            return window

        windows = patch.object(tk, "Toplevel", hidden)
        windows.start()
        self.addCleanup(windows.stop)

    def finish_song(self, notes):
        data = dict(self.data, has_score=True)
        self.panel.update_board(data)
        if self.view.window is None:
            self.panel.mimic.invoke()
        sheet = self.view.sheet
        sheet.winfo_width = lambda: 940
        sheet.winfo_height = lambda: 520
        tune = dict(phase=2, notes=notes, shift=0, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        self.panel.update_board(data)
        return data

    def sing_take(self, data, notes):
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        tune = dict(phase=2, notes=notes, shift=0, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        self.panel.update_board(data)

    def click_note(self, index, extend=False):
        sheet = self.view.sheet
        left, y, right, _ = sheet.coords(f"note:{index}")
        self.view.select_note(SimpleNamespace(x=(left+right)/2, y=y), extend=extend)

    def test_transfer_intervals_preserves_first_pitch_and_time(self):
        notes = [(0, 5, 52), (5, 5, 59), (11, 12, 60), (27, 7, 58), (40, 5, 110)]
        self.finish_song(notes)
        v = self.view
        menu = v.edit_menu.transfer
        v.select(0)
        v.select(1, True)
        menu.invoke(0)
        v.select(2)
        self.assertEqual(menu.entrycget(2, "state"), "disabled")
        v.select(3, True)
        menu.invoke("最初の音に合わせて貼り付け")
        self.assertEqual(v.editor.notes[2:4], ((11, 12, 60), (27, 7, 67)))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        v.select(4)
        v.select(3, True)
        self.assertEqual(menu.entrycget(2, "state"), "normal")
        v.editor.pitches = (12, 115)
        v.draw()
        self.assertEqual(menu.entrycget(2, "state"), "disabled")

    def test_transfer_rhythm_scales_both_edges_and_refuses_lost_notes(self):
        notes = [(1, 4, 56), (7, 4, 67), (15, 14, 72), (29, 6, 69), (38, 1, 72)]
        self.finish_song(notes)
        v = self.view
        menu = v.edit_menu.rhythm
        v.select(0)
        v.select(1, True)
        menu.invoke(0)
        v.select(2)
        self.assertEqual(menu.entrycget(1, "state"), "disabled")
        v.select(3, True)
        menu.invoke(1)
        self.assertEqual(v.editor.notes[2:4], ((15, 8, 72), (27, 8, 69)))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        v.editor.rhythm = ((0, 1), (5, 100))
        v.draw()
        self.assertEqual(menu.entrycget(1, "state"), "disabled")

    def test_variation_trim_intro(self):
        v = self.view
        label = "歌い出しを曲頭に合わせる"
        notes = [(9, 6, 60), (19, 2, 61), (31, 4, 62)]
        self.finish_song(notes)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, ((0, 6, 60), (10, 2, 61), (22, 4, 62)))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        self.assertIsNone(v.selection())

    def test_variation_breath(self):
        v = self.view
        label = "ここから200ms休みを入れる"
        notes = [(4, 5, 50), (13, 6, 51), (230, 10, 47)]
        self.finish_song(notes)
        v.select(1)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (23, 6, 51), (240, 10, 47)))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_close_gap(self):
        v = self.view
        label = "直前の休符を削って詰める"
        notes = [(4, 5, 50), (13, 6, 51), (30, 10, 47)]
        self.finish_song(notes)
        v.select(1)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (9, 6, 51), (26, 10, 47)))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_retrograde_pitches(self):
        v = self.view
        label = "音の高さだけを逆順にする"
        notes = [(2, 3, 55), (5, 9, 45), (16, 4, 70), (23, 7, 90)]
        self.finish_song(notes)
        v.select(1)
        v.select(3, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (5, 9, 90), notes[2], (23, 7, 45)))
        menu.invoke(label)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_rhythm_only(self):
        v = self.view
        label = "リズム練習（最初の高さに統一）"
        notes = [(2, 3, 55), (5, 9, 45), (16, 4, 70), (23, 7, 90)]
        self.finish_song(notes)
        v.select(1)
        v.select(2, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], notes[1], (16, 4, 45), notes[3]))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.selection(), (1, 2))

    def test_variation_short_gaps(self):
        v = self.view
        label = "80ms以内の隙間をつなぐ"
        notes = [(1, 3, 55), (5, 9, 45), (18, 4, 70), (27, 7, 90), (35, 8, 61)]
        self.finish_song(notes)
        v.select(0)
        v.select(3, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, ((1, 4, 55), (5, 13, 45), *notes[2:]))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")

    def test_variation_roll(self):
        v = self.view
        label = "約100msごとに同音を連打"
        notes = [(3, 11, 50), (20, 4, 58), (28, 15, 72), (51, 9, 49)]
        self.finish_song(notes)
        v.select(0)
        v.select(2, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, ((3, 6, 50), (9, 5, 50), notes[1],
                                          (28, 5, 72), (33, 5, 72), (38, 5, 72), notes[3]))
        self.assertEqual(v.selection(), (0, 5))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.selection(), (0, 2))

    def test_variation_grace(self):
        v = self.view
        label = "最後の音に半音下の前打音"
        notes = [(0, 10, 12), (15, 5, 74), (20, 8, 58), (32, 15, 72)]
        self.finish_song(notes)
        menu = v.edit_menu.variations
        v.select(0)
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.select(1)
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.select(2, True)
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (*notes[:2], (20, 3, 57), (23, 5, 58), notes[3]))
        self.assertEqual(v.selection(), (1, 3))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_pentatonic(self):
        v = self.view
        label = "最初の音を主音にした長調の五音音階"
        notes = [(2, 3, 52), (5, 9, 62), (16, 4, 61), (23, 7, 67), (31, 6, 115), (40, 2, 12)]
        self.finish_song(notes)
        v.select(1)
        v.select(5, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual([k for _, _, k in v.editor.notes], [52, 62, 62, 66, 114, 14])
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_answer_up(self):
        v = self.view
        label = "100ms後に全音上で応答"
        notes = [(0, 5, 114), (8, 9, 62), (20, 4, 61), (27, 180, 60)]
        self.finish_song(notes)
        menu = v.edit_menu.variations
        for index in (0, 3):
            v.select(index)
            self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.select(1)
        v.select(2, True)
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (*notes[:3], (29, 9, 64), (41, 4, 63), (48, 180, 60)))
        self.assertEqual(v.selection(), (3, 4))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_variation_pedal(self):
        v = self.view
        label = "長い音の後半に低い主音を挟む"
        notes = [(1, 8, 23), (10, 9, 60), (20, 4, 61), (27, 8, 75)]
        self.finish_song(notes)
        v.select(0)
        menu = v.edit_menu.variations
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.select(1)
        v.select(3, True)
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (10, 4, 60), (14, 5, 48),
                                          notes[2], (27, 4, 75), (31, 4, 48)))
        self.assertEqual(v.selection(), (1, 5))

    def test_variation_accelerando(self):
        v = self.view
        label = "次第に速く（区間の長さを固定）"
        notes = [(i*10+3, 10, 60+i) for i in range(4)] + [(45, 6, 63)]
        self.finish_song(notes)
        v.select(0)
        v.select(3, True)
        menu = v.edit_menu.variations
        menu.invoke(label)
        self.assertEqual(v.editor.notes, ((3, 14, 60), (17, 11, 61), (28, 9, 62), (37, 6, 63), notes[4]))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        self.finish_song([(0, 98, 60), (98, 1, 62), (99, 1, 63)])
        v.select(0)
        v.select(2, True)
        self.assertEqual(menu.entrycget(label, "state"), "disabled")

    @patch("melody_view.messagebox.showinfo")
    def test_report_register(self, info):
        v = self.view
        label = "音域と中心の音"
        self.finish_song([(0, 6, 60), (6, 10, 70), (16, 6, 60), (22, 1, 75)])
        v.select(0)
        v.select(2, True)
        v.arrange.key_menu.invoke(16)
        v.arrange.chords.set(True)
        v.analysis.invoke(label)
        result = info.call_args.args[1]
        self.assertIn("最低音 ミ4", result)
        self.assertIn("最高音 レ5", result)
        self.assertIn("10半音", result)
        self.assertIn("鳴る音は ミ4", result)
        self.assertEqual(v.selection(), (0, 2))

    @patch("melody_view.messagebox.showinfo")
    def test_report_widest_leap(self, info):
        v = self.view
        label = "一番大きい跳躍"
        self.finish_song([(0, 6, 64), (6, 10, 60), (16, 6, 70), (22, 1, 60)])
        v.analysis.invoke(label)
        self.assertIn("2音目のド4から3音目のラ♯4へ、10半音上がります", info.call_args.args[1])
        v.select(2)
        v.analysis.invoke(label)
        self.assertIn("2音以上", info.call_args.args[1])
        v.select(3, True)
        v.analysis.invoke(label)
        self.assertIn("10半音下がります", info.call_args.args[1])

    @patch("melody_view.messagebox.showinfo")
    def test_report_pauses(self, info):
        v = self.view
        label = "息継ぎと休符の割合"
        self.finish_song([(10, 6, 61), (21, 4, 64), (25, 5, 60), (40, 10, 62)])
        v.arrange.speed.set(50)
        v.analysis.invoke(label)
        self.assertIn("2か所、演奏の37.5%です。最長は400ms", info.call_args.args[1])
        v.select(1)
        v.select(2, True)
        v.analysis.invoke(label)
        self.assertIn("ありません", info.call_args.args[1])

    @patch("melody_view.messagebox.showinfo")
    def test_report_motif(self, info):
        v = self.view
        label = "同じ音程で繰り返すモチーフ"
        keys = [60, 63, 67, 62, 70, 65, 68, 72, 67]
        self.finish_song([(i*10, 5, k) for i, k in enumerate(keys)])
        v.analysis.invoke(label)
        self.assertIn("1音目と6音目から4音", info.call_args.args[1])
        self.assertIn("+5半音", info.call_args.args[1])
        self.finish_song([(i*10, 5, 60+i) for i in range(5)])
        v.analysis.invoke(label)
        self.assertIn("ありません", info.call_args.args[1])

    @patch("score_player.MidiPort")
    def test_single_pitch(self, port):
        data = self.finish_song([(2, 5, 61), (10, 5, 72)])
        v = self.view
        label = "リズムだけを聴き比べる"
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")
        v.practice.toggle.invoke()
        self.sing_take(data, [(1, 6, 74), (9, 8, 81), (18, 8, 75)])
        v.training.invoke(label)
        self.assertEqual([(e.tick, e.key) for e in v.player.sequence if e.on],
                         [(0, 60), (160, 60), (760, 60), (920, 60), (1100, 60)])
        v.training.invoke("リズム比較を停止")
        self.assertFalse(v.player.playing)
        self.assertEqual(v.practice.reference[0].key, 61)

    @patch("score_player.MidiPort")
    def test_steady_pitch(self, port):
        data = self.finish_song([(2, 5, 61), (10, 5, 72)])
        v = self.view
        v.practice.toggle.invoke()
        self.sing_take(data, [(1, 6, 74), (9, 8, 74), (18, 8, 75)])
        v.training.invoke("高さだけを聴き比べる")
        self.assertEqual([(e.tick, e.key) for e in v.player.sequence if e.on],
                         [(0, 61), (250, 72), (950, 74), (1200, 74), (1450, 75)])
        self.assertEqual([e.tick for e in v.player.sequence if not e.on], [200, 450, 1150, 1400, 1650])
        v.training.invoke("高さ比較を停止")
        self.assertFalse(v.player.playing)
        self.assertEqual(v.practice.reference[0].start, 40)

    @patch("score_player.MidiPort")
    def test_duration_drill(self, port):
        data = self.finish_song([(i*10, 5, 60+i) for i in range(5)])
        v = self.view
        v.practice.toggle.invoke()
        attempt = [(i*20, 10, 65+i) for i in range(5)]
        self.sing_take(data, attempt)
        label = "音の長さが違う所を反復"
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")
        attempt[1] = (28, 10, 66)  # Late but the right length.
        attempt[3] = (60, 4, 68)
        self.sing_take(data, attempt)
        v.training.invoke(label)
        self.assertGreater(v.player.period, 0)
        self.assertEqual([e.key for e in v.player.sequence if e.on], [67, 68, 69, 67, 68, 69])
        v.training.invoke("音の長さの反復を停止")
        self.assertFalse(v.player.playing)
        self.sing_take(data, attempt[:3])
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")

    @patch("score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="pair.wav")
    def test_duet_wav(self, dialog, write):
        from io import BytesIO
        import numpy as np
        import wave
        data = self.finish_song([(2, 5, 60), (12, 5, 64)])
        v = self.view
        label = "比較WAVを保存（左にお手本・右に今回）…"
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")
        v.practice.toggle.invoke()
        self.sing_take(data, [(1, 20, 62), (25, 6, 66)])
        v.training.invoke(label)
        path, audio = write.call_args.args
        self.assertEqual(path, "pair.wav")
        with wave.open(BytesIO(audio)) as stream:
            self.assertEqual(stream.getnchannels(), 2)
            rate = stream.getframerate()
            self.assertEqual(stream.getnframes(), rate*3//5)
            pcm = np.frombuffer(stream.readframes(rate), dtype="<i2").reshape(-1, 2)
        self.assertFalse(pcm[rate//4:rate//3, 0].any())
        self.assertTrue(pcm[rate//4:rate//3, 1].any())
        self.assertTrue(pcm[rate*41//100:rate*47//100, 0].any())
        self.assertFalse(pcm[rate*41//100:rate*47//100, 1].any())
        self.sing_take(data, [(1, 6, 60)])
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")

    @patch("score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="click.wav")
    def test_metronome_wav(self, dialog, write):
        from score_wav import metronome_wav
        self.finish_song([(0, 20, 61), (64, 21, 70)])
        v = self.view
        v.arrange.waltz.set(True)
        v.arrange.toggle_waltz()
        v.arrange.speed.set(77)
        expected = metronome_wav(v.arrangement(), 77, beats=3)
        v.files.invoke("メトロノーム付きWAVを保存…")
        write.assert_called_once_with("click.wav", expected)

    @patch("score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="guide.wav")
    @patch("melody_view.messagebox.showinfo")
    def test_guide_wav(self, info, dialog, write):
        from score_wav import guide_wav
        self.finish_song([(2, 15, 64), (20, 12, 69)])
        v = self.view
        label = "歌い出しガイド付きカラオケWAVを保存…"
        v.files.invoke(label)
        info.assert_called_once()
        dialog.assert_not_called()
        v.arrange.chords.set(True)
        v.files.invoke(label)
        write.assert_called_once_with("guide.wav", guide_wav(v.arrangement()))

    @patch("score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="bells.wav")
    def test_bell_wav(self, dialog, write):
        from score_wav import bell_wav
        self.finish_song([(2, 15, 64), (20, 12, 69), (38, 6, 72)])
        v = self.view
        v.select(1)
        v.select(2, True)
        v.arrange.speed.set(132)
        v.arrange.canon.set(True)
        v.files.invoke("クリスマスベルWAVを保存…")
        write.assert_called_once_with("bells.wav", bell_wav(v.arrangement(), 132))

    @patch("score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="ladder.wav")
    def test_ladder_wav(self, dialog, write):
        from score_wav import ladder_wav
        self.finish_song([(2, 15, 64), (20, 12, 69), (38, 6, 72)])
        v = self.view
        v.select(1)
        v.arrange.speed.set(125)
        expected = ladder_wav(v.arrangement(), 125)
        v.files.invoke("段階練習WAV（80%・90%・本番）を保存…")
        write.assert_called_once_with("ladder.wav", expected)
        self.assertEqual(v.arrange.speed.get(), 125)
        self.assertEqual(v.selection(), (1, 1))

    def test_rotate_pitches(self):
        notes = [(1, 3, 45), (5, 8, 60), (14, 2, 61), (16, 7, 65)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        label = "先頭の高さを末尾に送る"
        self.assertEqual(v.edit_menu.phrase.entrycget(label, "state"), "disabled")
        v.select(3, True)
        v.edit_menu.phrase.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (5, 8, 61), (14, 2, 65), (16, 7, 60)))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        self.assertEqual(v.selection(), (1, 3))

    def test_return_trip(self):
        notes = [(0, 2, 56), (3, 3, 60), (8, 2, 62), (11, 7, 65), (21, 5, 69)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        v.select(3, True)
        v.edit_menu.phrase.invoke("最後の音で折り返す")
        self.assertEqual(v.editor.notes, (*notes[:4], (19, 2, 62), (23, 3, 60), (29, 5, 69)))
        self.assertEqual(v.selection(), (1, 5))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        from score_editor import return_trip
        self.assertIsNone(return_trip(((0, 3, 45), (230, 2, 62)), 0, 1))

    def test_fit_register(self):
        from itertools import product
        keys = [47, 60, 89, 58]
        notes = [(0, 2, 41)] + [(3*i, 2, key) for i, key in enumerate(keys, 1)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        v.select(4, True)
        v.edit_menu.phrase.invoke("ド4〜ソ5に収めて跳躍を減らす")
        folded = tuple(k for _, _, k in v.editor.notes[1:])
        self.assertEqual(v.editor.notes[0], notes[0])
        self.assertEqual([n[:2] for n in v.editor.notes], [n[:2] for n in notes])

        def cost(path):
            return sum((a-b)**2 for a, b in zip(path, path[1:])), sum(abs(a-b) for a, b in zip(path, keys))

        choices = product(*[[k for k in range(60, 80) if (key-k) % 12 == 0] for key in keys])
        self.assertEqual(folded, min(choices, key=cost))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_dotted_pairs(self):
        notes = [(0, 3, 55), (4, 4, 60), (10, 4, 62), (15, 1, 64), (16, 1, 65), (17, 3, 67)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        v.select(5, True)
        label = "二音ごとに付点リズムを付ける"
        v.edit_menu.phrase.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (4, 6, 60), (12, 2, 62), *notes[3:]))
        self.assertEqual(v.edit_menu.phrase.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    @patch("score_player.MidiPort")
    def test_best_comparison_skips_duplicates_and_keeps_one_beat_between_takes(self, port):
        data = self.finish_song([(0, 10, 60), (10, 10, 62)])
        v = self.view
        v.practice.toggle.invoke()
        self.sing_take(data, [(2, 8, 64), (10, 10, 66)])
        self.assertEqual(v.training.entrycget("ベストと今回を聴き比べる", "state"), "disabled")
        self.sing_take(data, [(1, 12, 63), (14, 10, 67)])
        v.training.invoke("ベストと今回を聴き比べる")
        self.assertIn("ベスト", v.heading())
        self.assertEqual([e.key for e in v.player.sequence if e.on], [64, 66, 63, 67])
        self.assertEqual(v.player.sequence[4].tick - v.player.sequence[3].tick, 500)
        v.training.invoke("ベストとの聴き比べを停止")
        self.assertFalse(v.player.playing)

    @patch("melody_view.score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="practice.csv")
    def test_practice_csv_uses_projected_pitch_and_times(self, dialog, write):
        data = self.finish_song([(0, 10, 60), (10, 8, 62), (20, 10, 64)])
        v = self.view
        v.practice.toggle.invoke()
        self.sing_take(data, [(5, 18, 65), (27, 12, 66), (45, 20, 69)])
        v.training.invoke("音程とタイミングのずれをCSVで保存…")
        path, content = write.call_args.args
        self.assertEqual(path, "practice.csv")
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        rows = content.decode("utf-8-sig").splitlines()
        self.assertEqual(rows[1:], ["1,65,65,0,0,-40", "2,67,66,-1,40,-40", "3,69,69,0,0,0"])
        self.sing_take(data, [(0, 10, 65), (10, 10, 67)])
        self.assertEqual(v.training.entrycget(10, "state"), "disabled")
        v.save_practice()
        dialog.assert_called_once()

    @patch("melody_view.messagebox.showerror")
    @patch("melody_view.filedialog.askopenfilename", return_value="replay.csv")
    def test_open_usb_csv_preserves_rests_and_rejects_invalid_rows(self, dialog, error):
        from io import BytesIO
        from score import csv_file, original
        self.finish_song([(0, 10, 65)])
        v = self.view
        score = ((2, 10, 60), (14, 10, 62))
        raw = csv_file(original(score))
        with patch("pathlib.Path.open", return_value=BytesIO(raw)):
            v.files.invoke("原譜CSVを開く…")
        error.assert_not_called()
        self.assertTrue(v.loaded)
        self.assertEqual(v.editor.notes, score)
        for old, new in [("ド4", "レ4"), ("主旋律", "伴奏"), ("280.000", "220.000"),
                         ("280.000", "280.001"), ("280.000", "301"), ("280.000", "4980")]:
            with self.subTest(value=new):
                broken = raw.replace(old.encode(), new.encode())
                with patch("pathlib.Path.open", return_value=BytesIO(broken)):
                    v.files.invoke("原譜CSVを開く…")
                error.assert_called_once()
                error.reset_mock()
                self.assertEqual(v.editor.notes, score)

    @patch("score_player.MidiPort")
    def test_waltz_counts_in_and_accents_every_three_beats(self, port):
        self.finish_song([(0, 100, 60)])
        v = self.view
        v.arrange.menu.invoke("ワルツ伴奏（低音・和音・和音）")
        v.arrange.menu.invoke("試聴に3拍の合図とメトロノーム")
        v.preview.invoke()
        events = [e for e in v.player.sequence if e.on]
        self.assertEqual([e.key for e in events if e.channel == 9], [76, 77, 77, 76, 77, 77, 76])
        self.assertEqual([e.tick for e in events if e.channel == 0], [1500])
        v.preview.invoke()
        v.arrange.menu.invoke("コード伴奏")
        self.assertIn("4拍の合図", v.arrange.summary.get())
        v.preview.invoke()
        self.assertEqual([e.tick for e in v.player.sequence if e.on and e.channel == 0], [2000])

    @patch("melody_view.score_project.write")
    @patch("melody_view.filedialog.asksaveasfilename", return_value="backing.wav")
    @patch("melody_view.messagebox.showinfo")
    def test_backing_export_requires_another_voice(self, info, dialog, write):
        from score_wav import backing_wav
        self.finish_song([(0, 25, 62), (25, 25, 60)])
        v = self.view
        label = "カラオケWAVを保存（主旋律なし）…"
        v.files.invoke(label)
        info.assert_called_once()
        dialog.assert_not_called()
        write.assert_not_called()
        v.arrange.menu.invoke("コード伴奏")
        v.files.invoke(label)
        write.assert_called_once_with("backing.wav", backing_wav(v.arrangement()))

    @patch("melody_view.score_project.write")
    def test_counted_wav_freezes_tempo_and_waltz_before_the_dialog(self, write):
        from score_wav import counted_wav
        self.finish_song([(0, 25, 62)])
        v = self.view
        v.arrange.menu.invoke("ワルツ伴奏（低音・和音・和音）")
        v.arrange.speed_menu.invoke(0)
        expected = counted_wav(v.arrangement(), 50, beats=3)

        def choose(**options):
            v.arrange.reset()
            return "count.wav"

        with patch("melody_view.filedialog.asksaveasfilename", side_effect=choose):
            v.files.invoke("カウント付きWAVを保存…")
        write.assert_called_once_with("count.wav", expected)

    def test_equal_lengths_hold_outer_boundaries(self):
        notes = [(0, 2, 59), (2, 3, 60), (8, 1, 62), (12, 1, 64), (15, 10, 69)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        v.select(3, True)
        menu = v.edit_menu.phrase
        label = "音の長さを均等にする"
        menu.invoke(label)
        self.assertEqual(v.editor.notes, (notes[0], (2, 4, 60), (6, 3, 62), (9, 4, 64), notes[4]))
        self.assertEqual(menu.entrycget(label, "state"), "disabled")
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))

    def test_heal_only_short_gaps_within_selection(self):
        notes = [(0, 5, 60), (7, 4, 60), (14, 3, 60), (17, 7, 60), (28, 5, 60), (33, 4, 65)]
        self.finish_song(notes)
        v = self.view
        v.select(1)
        v.select(5, True)
        v.edit_menu.phrase.invoke("60ms以内で切れた同音をつなぐ")
        self.assertEqual(v.editor.notes, (notes[0], (7, 17, 60), *notes[4:]))
        self.assertEqual(v.selection(), (1, 3))
        v.restore(False)
        self.assertEqual(v.editor.notes, tuple(notes))
        self.assertEqual(v.selection(), (1, 5))

    @patch("score_player.MidiPort")
    def test_drill_worst_timing_in_sung_tempo(self, port):
        song = [(i*10, 6, 60+i) for i in range(5)]
        data = self.finish_song(song)
        v = self.view
        v.practice.toggle.invoke()
        attempt = [(i*20, 12, 65+i) for i in range(5)]
        self.sing_take(data, attempt)
        label = "リズムのずれた所を反復"
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")
        attempt[2] = (43, 9, 67)
        self.sing_take(data, attempt)
        v.training.invoke(label)
        self.assertGreater(v.player.period, 0)
        self.assertEqual([(e.tick, e.key) for e in v.player.sequence if e.on],
                         [(500, 66), (900, 67), (1300, 68), (2040, 66), (2500, 67), (2840, 68)])
        v.training.invoke("リズム反復を停止")
        self.assertFalse(v.player.playing)
        self.sing_take(data, attempt[:3])
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")

    @patch("score_player.MidiPort")
    def test_hear_two_voices_together(self, port):
        data = self.finish_song([(2, 5, 60), (7, 5, 64), (12, 5, 67)])
        v = self.view
        v.practice.toggle.invoke()
        self.sing_take(data, [(1, 9, 63), (10, 9, 68), (21, 10, 70)])
        v.training.invoke("お手本と今回を重ねて聴く")
        self.assertIn("重ねて", v.heading())
        seq = v.player.sequence
        self.assertEqual([(e.tick, e.key) for e in seq if e.channel == 1 and e.on],
                         [(0, 63), (200, 67), (400, 70)])
        self.assertEqual([(e.tick, e.key) for e in seq if e.channel == 0 and e.on],
                         [(0, 63), (180, 68), (400, 70)])
        v.training.invoke("重ね聴きを停止")
        self.assertFalse(v.player.playing)

    def test_export_best_retains_original_frame_offsets_and_default_settings(self):
        import score_project
        target = [(1, 8, 60), (12, 8, 67)]
        data = self.finish_song(target)
        v = self.view
        label = "音程ベストを譜面で保存…"
        self.assertEqual(v.training.entrycget(label, "state"), "disabled")
        v.practice.toggle.invoke()
        self.sing_take(data, target)
        self.sing_take(data, [(0, 10, 60), (10, 10, 59)])
        v.arrange.key_menu.invoke(16)
        before = v.arrangement()
        with patch("melody_view.filedialog.asksaveasfilename", return_value="best.json"), \
             patch("score_project.write") as write:
            v.training.invoke(label)
        self.assertEqual(score_project.decode(write.call_args.args[1]), (tuple(target), score_project.DEFAULTS))
        self.assertEqual(v.arrangement(), before)
        self.assertTrue(self.commands.empty())

    def test_previous_score_restores_edits_and_settings_but_not_board(self):
        data = self.finish_song([(1, 5, 60), (8, 5, 64)])
        v = self.view
        v.select(0)
        v.edit_menu.menu.invoke("半音上げる")
        v.arrange.key_menu.invoke(14)
        new = [(0, 8, 70), (9, 12, 75)]
        self.sing_take(data, new)
        v.arrange.reset()
        v.select(1)
        v.edit_menu.menu.invoke("半音下げる")
        with patch("melody_view.messagebox.askyesno", side_effect=(False, True)):
            v.files.invoke("end")
            self.assertEqual(v.displayed_notes()[1][2], 74)
            v.files.invoke("end")
        self.assertEqual([n.key for n in v.arrangement()], [63, 66])
        self.assertEqual(v.notes, new)
        self.assertIn("聞き取り前", v.caption(0)[0])
        self.assertIsNone(v.selection())
        self.assertTrue(self.commands.empty())
        self.panel.update_board({})
        self.assertIsNone(v.previous_score)
        self.assertEqual(v.files.entrycget("end", "state"), "disabled")

    def test_restore_after_failed_take(self):
        data = self.finish_song([(0, 8, 60), (9, 5, 63)])
        v = self.view
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        self.assertEqual(v.files.entrycget("end", "state"), "disabled")
        self.panel.update_board(dict(data, tune=dict(phase=3)))
        self.panel.update_board(dict(data, has_score=False))
        v.files.invoke("end")
        self.assertEqual([n.key for n in v.arrangement()], [60, 63])
        self.assertEqual(v.replay["state"], "disabled")

    def test_diatonic_thirds_replace_canon_follow_transpose_and_save(self):
        import score_project
        from score import Note
        from score_scales import thirds
        self.finish_song([(i*10, 10, k) for i, k in enumerate([60, 62, 64, 65, 67, 69, 71, 72])])
        v = self.view
        a = v.arrange
        a.canon_menu.invoke("1拍遅れ")
        a.key_menu.invoke(14)
        a.harmony_menu.invoke("三度上")
        self.assertFalse(a.canon.get())
        song = v.arrangement()
        self.assertEqual([n.key for n in song if n.channel == 1], [66, 67, 69, 71, 73, 74, 76, 78])
        self.assertEqual([n.start for n in song[:8]], [n.start for n in song[8:]])
        settings = a.settings()
        a.canon_menu.invoke("2拍遅れ")
        self.assertEqual(a.harmony.get(), 0)
        a.load(score_project.decode(score_project.encode(v.editor.notes, settings))[1])
        self.assertEqual(v.arrangement(), song)
        with self.assertRaises(ValueError):
            score_project.decode(score_project.encode(v.editor.notes, dict(settings, canon=True)))
        with patch("melody_view.filedialog.asksaveasfilename", return_value="voices.mid"), \
             patch("score_project.write") as write:
            v.files.invoke("声部別のMIDIを保存…")
        self.assertIn(b"Harmony", write.call_args.args[1])
        a.harmony_menu.invoke("三度下")
        self.assertEqual(v.arrangement()[8].key, 59)
        a.menu.invoke("輪唱（1拍遅れ）")
        self.assertEqual(a.harmony.get(), 0)
        for k, direction in ((0, -1), (127, 1)):
            self.assertIn(thirds([Note(0, 50, k, 0)], direction)[1].key, range(128))

    def test_chord_windows_match_heading_and_saved_arrangement(self):
        import score_project
        song = [(i*25, 25, k) for i, k in enumerate((60, 62, 64, 67))]
        self.finish_song(song)
        v = self.view
        a = v.arrange
        for beats in (1, 2, 3, 4):
            a.chord_menu.invoke(f"{beats}拍ずつ")
            self.assertTrue(a.chords.get())
            self.assertIn(f"{beats}拍ずつ", v.heading())
            self.assertEqual([n.start for n in v.arrangement() if n.channel == 2][::3],
                             list(range(0, 2000, beats*500)))
            self.assertEqual(len(v.parts()[1]), (4+beats-1)//beats)
        settings = a.settings()
        a.reset()
        self.assertFalse(a.chords.get())
        self.assertEqual(a.chord_beats.get(), 2)
        a.load(score_project.decode(score_project.encode(song, settings))[1])
        self.assertEqual(a.chord_beats.get(), 4)
        for bad in (0, 5, True):
            with self.assertRaises(ValueError):
                score_project.decode(score_project.encode(song, {"chord_beats": bad}))

    def test_waltz_alternates_bass_and_upper_voices_and_clips_last_bar(self):
        import score_project
        song = [(0, 75, 60), (75, 10, 62)]
        self.finish_song(song)
        v = self.view
        a = v.arrange
        waltz = "ワルツ伴奏（低音・和音・和音）"
        a.menu.invoke("伴奏を分散和音にする")
        a.menu.invoke(waltz)
        self.assertFalse(a.arpeggio.get())
        self.assertIn("ワルツ（3拍ずつ）", v.heading())
        backing = [n for n in v.arrangement() if n.channel == 2]
        self.assertEqual([n.key for n in backing], [36, 52, 55, 52, 55, 38])
        self.assertEqual([n.start for n in backing], [0, 500, 500, 1000, 1000, 1500])
        self.assertEqual(backing[-1].end, 1700)
        from score import accompaniment, original
        late, _ = accompaniment(original([(72, 2, 60)]), waltz=True)
        self.assertEqual([(n.start, n.end) for n in late], [(1440, 1480)] * 2)
        settings = a.settings()
        a.menu.invoke("伴奏を分散和音にする")
        self.assertFalse(a.waltz.get())
        a.load(score_project.decode(score_project.encode(song, settings))[1])
        a.menu.invoke("転回形で伴奏を滑らかにつなぐ")
        self.assertTrue(a.waltz.get())
        a.chord_menu.invoke("2拍ずつ")
        self.assertFalse(a.waltz.get())
        for change in (dict(arpeggio=True), dict(chord_beats=2), dict(chords=False)):
            with self.assertRaises(ValueError):
                score_project.decode(score_project.encode(song, settings | change))

    def test_inspect_original_note(self):
        data = self.finish_song([(0, 25, 60), (27, 1, 61)])
        view = self.view
        self.assertTrue(view.sheet.bind("<Button-1>"))
        self.click_note(0)
        self.assertIn("ド4", view.caption(0)[0])
        self.click_note(1)
        title, detail = view.caption(0)
        self.assertIn("ド♯4", title)
        self.assertIn("開始 0.54 秒", detail)
        self.assertIn("長さ 0.02 秒", detail)
        view.select_note(SimpleNamespace(x=5, y=5))
        self.assertIsNone(view.selected)
        self.click_note(1)
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.assertIsNone(view.selected)
        self.assertTrue(self.commands.empty())

    def test_midi_save_requires_an_idle_score_and_a_path(self):
        data = self.finish_song([(0, 10, 60)])
        view = self.view
        with patch("melody_view.filedialog.asksaveasfilename", return_value="") as dialog, \
             patch("score_project.write") as write:
            view.save.invoke()
            write.assert_not_called()
            dialog.return_value = "test.mid"
            view.save.invoke()
            self.assertTrue(write.call_args.args[1].startswith(b"MThd"))
            write.side_effect = OSError("test")
            with patch("melody_view.messagebox.showerror") as error:
                view.save.invoke()
                error.assert_called_once()
            dialog.reset_mock()
            self.panel.update_board(dict(data, tune=dict(phase=2, notes=view.notes, frame=0, shift=0)))
            view.save.invoke()
            self.panel.update_board({})
            view.save.invoke()
            dialog.assert_not_called()

    def test_phrase_caption_uses_score_time_and_chronological_interval(self):
        self.finish_song([(5, 3, 67), (15, 4, 60), (20, 10, 67)])
        view = self.view
        self.click_note(1)
        self.click_note(0, extend=True)
        detail = view.caption(0)[1]
        self.assertIn("ソ4 → ド4（-7 半音）", detail)
        self.assertIn("0.28 秒", detail)
        self.click_note(0)
        self.click_note(1, extend=True)
        view.arrange.speed_menu.invoke(0)
        view.arrange.menu.invoke("逆行（終わりから）")
        self.assertEqual(view.caption(0)[1], detail)
        self.click_note(2, extend=True)
        self.assertIn("同じ高さ", view.caption(0)[1])
        self.assertIn("0.50 秒", view.caption(0)[1])
        self.click_note(1)
        self.click_note(2, extend=True)
        self.assertIn("+7 半音", view.caption(0)[1])

    def test_select_backwards_then_clear_phrase(self):
        from score import midi_file, original

        notes = [(0, 10, 60), (11, 3, 65), (17, 4, 66), (21, 2, 69)]
        self.finish_song(notes)
        view = self.view
        self.assertTrue(view.sheet.bind("<Shift-Button-1>"))
        self.click_note(2)
        self.click_note(1, extend=True)
        self.assertEqual(view.selection(), (1, 2))
        self.assertIn("2 〜 3 音目", view.caption(0)[0])
        with patch("melody_view.filedialog.asksaveasfilename", return_value="test.mid"), \
             patch("score_project.write") as write:
            view.save.invoke()
            write.assert_called_once_with(ANY, midi_file(original([(0, 3, 65), (6, 4, 66)])))
            self.click_note(3, extend=True)
            self.assertEqual(view.selection(), (2, 3))
            view.select_note(SimpleNamespace(x=5, y=5))
            view.save.invoke()
            write.assert_called_with(ANY, midi_file(original(notes)))

    @patch("score_player.MidiPort")
    def test_preview_stops_on_user_action_new_attempt_and_close(self, port):
        data = self.finish_song([(0, 10, 60), (12, 14, 62)])
        view = self.view
        self.click_note(1)
        view.preview.invoke()
        self.assertTrue(view.player.playing)
        self.assertEqual(view.player.active, {1})
        self.assertEqual(port.return_value.send.call_args.args[0], b"\x90\x3e\x50")
        view.preview.invoke()
        self.assertFalse(view.player.playing)
        view.preview.invoke()
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.assertFalse(view.player.playing)
        view.preview.invoke()
        self.assertEqual(port.call_count, 2)
        self.finish_song([(0, 10, 64)])
        view.preview.invoke()
        view.close()
        self.assertFalse(view.player.playing)
        self.assertEqual(port.return_value.close.call_count, 3)
        self.assertTrue(self.commands.empty())

    @patch("melody_view.messagebox.showerror")
    @patch("score_player.MidiPort", side_effect=OSError)
    def test_unavailable_midi_device_keeps_save_enabled(self, port, error):
        self.finish_song([(0, 10, 60)])
        self.view.preview.invoke()
        error.assert_called_once()
        self.assertFalse(self.view.player.playing)
        self.assertEqual(self.view.save["state"], "normal")

    @patch("score_player.MidiPort")
    def test_arrangement_speed_is_shared_by_preview_and_save(self, port):
        self.finish_song([(0, 10, 60)])
        view = self.view
        view.preview.invoke()
        view.arrange.speed_menu.invoke(0)
        self.assertFalse(view.player.playing)
        self.assertIn("50%", view.arrange.summary.get())
        with patch.object(view.player, "play") as play:
            view.preview.invoke()
            self.assertEqual(play.call_args.args[1], 50)
            view.arrange.menu.invoke("繰り返し試聴")
            view.preview.invoke()
            self.assertTrue(play.call_args.kwargs["loop"])
            view.arrange.menu.invoke("試聴に4拍の合図とメトロノーム")
            view.preview.invoke()
            self.assertTrue(play.call_args.kwargs["click"])
        with patch("melody_view.filedialog.asksaveasfilename", return_value="test.mid"), \
             patch("score_project.write") as write:
            view.save.invoke()
            self.assertEqual(write.call_args.args[1][26:29], bytes.fromhex("0f4240"))

    def test_smooth_accompaniment_toggles_and_survives_project_reload(self):
        import score_project

        self.finish_song([(0, 50, 60), (50, 50, 71)])
        view = self.view
        view.arrange.menu.invoke("転回形で伴奏を滑らかにつなぐ")
        self.assertTrue(view.arrange.chords.get())
        self.assertIn("転回形", view.arrange.summary.get())
        chords = [n.key for n in view.arrangement() if n.channel == 2]
        self.assertEqual(len(chords), 6)
        self.assertTrue(all(abs(a-b) == 1 for a, b in zip(chords, chords[3:])))
        saved = score_project.encode(view.displayed_notes(), view.arrange.settings())
        view.arrange.menu.invoke("コード伴奏")
        self.assertFalse(view.arrange.smooth.get())
        view.arrange.load(score_project.decode(saved)[1])
        self.assertEqual(chords, [n.key for n in view.arrangement() if n.channel == 2])

    def test_canon_interval_transposes_only_the_second_voice_and_survives_reload(self):
        import score_project

        self.finish_song([(0, 6, 60), (9, 7, 115)])
        view = self.view
        view.arrange.key_menu.invoke(24)
        view.arrange.interval_menu.invoke("完全5度上")
        self.assertIn("完全5度上", view.arrange.summary.get())
        self.assertEqual([n.key for n in view.arrangement()], [72, 127, 79, 122])
        saved = score_project.encode(view.displayed_notes(), view.arrange.settings())
        view.arrange.reset()
        self.assertEqual(len(view.arrangement()), 2)
        view.arrange.load(score_project.decode(saved)[1])
        self.assertEqual([n.key for n in view.arrangement()], [72, 127, 79, 122])
        view.arrange.interval_menu.invoke("1オクターブ下")
        self.assertEqual([n.key for n in view.arrangement()], [72, 127, 60, 115])
        with self.assertRaises(ValueError):
            score_project.decode(score_project.encode(view.displayed_notes(), {"canon_interval": 4}))

    def test_shift_keeps_board_song_and_shows_pc_pitch(self):
        notes = [(0, 4, 60), (4, 8, 67)]
        self.finish_song(notes)
        view = self.view
        self.click_note(0)
        view.arrange.key_menu.invoke(13)
        self.assertEqual(view.arrangement()[0].key, 61)
        self.assertIn("PC ド♯4", view.caption(0)[0])
        labels = [view.sheet.itemcget(i, "text") for i in view.sheet.find_all()
                  if view.sheet.type(i) == "text"]
        self.assertIn(view.caption(0)[0], labels)
        self.assertIn("+1", view.arrange.summary.get())
        self.assertEqual(view.notes, notes)
        view.arrange.key_menu.invoke(12)
        self.assertEqual(view.arrangement()[0].key, 60)
        self.assertNotIn("PC", view.caption(0)[0])
        self.assertTrue(self.commands.empty())

    @patch("score_player.MidiPort")
    def test_retrograde_highlights_original_last_note_first(self, port):
        self.finish_song([(0, 8, 60), (10, 10, 64), (22, 10, 67)])
        view = self.view
        menu = view.arrange.menu
        menu.invoke("逆行（終わりから）")
        self.assertIn("逆行", view.arrange.summary.get())
        view.preview.invoke()
        self.assertEqual(view.player.active, {2})
        self.assertEqual(port.return_value.send.call_args.args[0][1], 67)
        menu.invoke("逆行（終わりから）")
        self.assertFalse(view.player.playing)
        self.assertEqual(view.arrangement()[0].key, 60)

    def test_quantization_can_be_switched_off_again(self):
        self.finish_song([(1, 7, 60), (15, 8, 65)])
        view = self.view
        menu = view.arrange.grid_menu
        menu.invoke("16分音符")
        self.assertEqual([(n.start, n.end) for n in view.arrangement()], [(0, 125), (250, 500)])
        self.assertIn("16分", view.arrange.summary.get())
        menu.invoke("8分音符")
        self.assertEqual(view.arrangement()[0].end, 250)
        menu.invoke("補正なし")
        self.assertEqual(view.arrangement()[0].start, 20)

    @patch("score_player.MidiPort")
    def test_canon_delay_menu_enables_echo_and_survives_project_reload(self, port):
        import score_project

        self.finish_song([(0, 5, 62)])
        view = self.view
        for beats in range(1, 5):
            view.arrange.canon_menu.invoke(f"{beats}拍遅れ")
            self.assertIn(f"{beats}拍遅れ", view.arrange.summary.get())
            self.assertEqual(view.arrangement()[1].start, beats*500)
        saved = score_project.encode(view.displayed_notes(), view.arrange.settings())
        view.arrange.reset()
        self.assertEqual(len(view.arrangement()), 1)
        self.assertEqual(view.arrange.canon_beats.get(), 2)
        view.arrange.load(score_project.decode(saved)[1])
        view.preview.invoke()
        self.assertEqual([e.tick for e in view.player.sequence if e.on], [0, 2000])
        view.arrange.menu.invoke("輪唱（4拍遅れ）")
        self.assertFalse(view.player.playing)
        self.assertEqual(len(view.arrangement()), 1)

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_round_keeps_highlight_until_second_voice_ends(self, clock, port):
        self.finish_song([(0, 80, 60)])
        view = self.view
        view.arrange.menu.invoke("輪唱（2拍遅れ）")
        self.assertIn("輪唱", view.arrange.summary.get())
        clock.return_value = 0
        view.preview.invoke()
        clock.return_value = 1.6
        with patch.object(view.player.root, "after") as after:
            # Cancel the real timer before manually advancing the test clock.
            view.player.root.after_cancel(view.player.timer)
            view.player.advance()
            self.assertEqual(after.call_args.args[0], 1000)
            self.assertEqual(view.player.active, {0})
            clock.return_value = 2.6
            view.player.advance()
        self.assertFalse(view.player.playing)
        self.assertEqual([c.args[0][0] for c in port.return_value.send.call_args_list],
                         [0x90, 0x91, 0x80, 0x81])

    @patch("score_player.MidiPort")
    def test_space_and_stop_end_round_without_starting_recording(self, port):
        data = self.finish_song([(0, 75, 60)])
        view = self.view
        view.arrange.menu.invoke("輪唱（2拍遅れ）")
        space = SimpleNamespace(keysym="space")
        for mic in (False, True):
            self.panel.update_board(dict(data, mic=mic))
            view.preview.invoke()
            view.shortcut(space)
            view.release(space)
            self.assertFalse(view.player.playing)
            view.preview.invoke()
            view.stop.invoke()
            self.assertFalse(view.player.playing)
            self.assertTrue(self.commands.empty())

    @patch("score_player.MidiPort")
    def test_arpeggio_agrees_across_caption_preview_and_export(self, port):
        from score import midi_file

        self.finish_song([(0, 50, 60)])
        view = self.view
        view.arrange.menu.invoke("伴奏を分散和音にする")
        self.assertTrue(view.arrange.chords.get())
        self.assertIn("分散和音", view.arrange.summary.get())
        view.preview.invoke()
        self.assertIn("【C】", view.heading())
        self.assertIn("分散和音", view.heading())
        self.assertEqual([e.key for e in view.player.sequence if e.on and e.channel == 2],
                         [48, 52, 55, 52])
        with patch("melody_view.filedialog.asksaveasfilename", return_value="demo.mid"), \
             patch("score_project.write") as write:
            view.save.invoke()
            write.assert_called_once_with(ANY, midi_file(view.arrangement()))
        view.arrange.menu.invoke("コード伴奏")
        self.assertFalse(view.player.playing)
        self.assertFalse(view.arrange.arpeggio.get())
        self.assertEqual(len(view.arrangement()), 1)
        view.arrange.menu.invoke("コード伴奏")
        self.assertEqual(len(view.arrangement()), 4)

    @patch("score_player.MidiPort")
    def test_chord_progression_matches_preview_and_midi(self, port):
        self.finish_song([(0, 12, 60), (12, 10, 64), (22, 24, 67), (50, 10, 62)])
        view = self.view
        view.arrange.menu.invoke("コード伴奏")
        self.assertIn("C ｜ D", view.heading())
        view.preview.invoke()
        self.assertIn("【C】", view.heading())
        messages = [c.args[0] for c in port.return_value.send.call_args_list if c.args[0][0] == 0x92]
        self.assertEqual([m[1] for m in messages], [48, 52, 55])
        with patch("melody_view.filedialog.asksaveasfilename", return_value="test.mid"), \
             patch("score_project.write") as write:
            view.save.invoke()
            for message in messages:
                self.assertIn(message, write.call_args.args[1])
        view.arrange.menu.invoke("元の演奏に戻す")
        self.assertNotIn("伴奏", view.heading())
        self.assertFalse(view.player.playing)

    def test_reference_survives_replay_and_failure_until_cleared(self):
        song = [(0, 12, 60), (12, 10, 64), (22, 24, 67)]
        data = self.finish_song(song)
        practice = self.view.practice
        practice.toggle.invoke()
        self.assertIn("次の鼻歌", practice.status["text"])
        self.finish_song(song)  # replay alone is not a new attempt
        self.assertNotIn("100%", practice.status["text"])
        listening = dict(data, tune=dict(phase=1, notes=[], frame=0))
        self.panel.update_board(listening)
        self.panel.update_board(dict(data, tune=dict(phase=3)))
        self.assertIn("お手本", practice.status["text"])
        self.panel.update_board(listening)
        self.finish_song([(0, 10, 57), (12, 10, 61), (24, 10, 64)])
        self.assertIn("音程 100%", practice.status["text"])
        practice.toggle.invoke()
        self.assertFalse(practice.reference)
        self.assertNotIn("100%", practice.status["text"])
        practice.toggle.invoke()
        self.panel.update_board({})
        self.assertFalse(practice.reference)
        self.assertTrue(self.commands.empty())

    def test_pc_reference_snapshots_selected_edits_without_arrangement(self):
        data = self.finish_song([(1, 4, 60), (7, 4, 62), (14, 3, 64)])
        view = self.view
        self.click_note(2)
        self.assertEqual(view.training.entrycget("選択区間をお手本に", "state"), "disabled")
        self.click_note(1, extend=True)
        view.edit_menu.menu.invoke("半音上げる")
        view.arrange.menu.invoke("逆行（終わりから）")
        view.training.invoke("選択区間をお手本に")
        reference = view.practice.reference
        self.assertEqual([(n.start, n.end, n.key) for n in reference], [(0, 80, 63), (140, 200, 65)])
        self.assertEqual([n.key for n in view.practice.score], [60, 62, 64])
        view.restore(False)
        self.assertEqual(view.practice.reference, reference)
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        self.assertEqual(view.training.entrycget(1, "state"), "disabled")
        tune = dict(phase=2, notes=[(0, 4, 63), (7, 3, 65)], shift=0, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        self.panel.update_board(data)
        self.assertIn("音程 100%", view.practice.status["text"])
        self.assertEqual(view.practice.history.count, 1)
        view.training.invoke("PCの譜面全体をお手本に")
        self.assertEqual(view.practice.history.count, 0)
        self.assertFalse(view.practice.attempted)
        self.assertTrue(self.commands.empty())

    def test_edited_reference_caption_distinguishes_board_replay(self):
        self.finish_song([(0, 10, 60), (10, 10, 62)])
        view = self.view
        self.click_note(1)
        for _ in range(5):
            view.edit_menu.menu.invoke("半音上げる")
        view.clear_selection(None)
        self.assertEqual(view.practice.toggle["text"], "本体の曲をお手本に")
        view.training.invoke("PCの譜面全体をお手本に")
        self.assertEqual([n.key for n in view.practice.reference], [60, 67])
        detail = view.caption(0)[1]
        self.assertIn("本体の再演は元の鼻歌", detail)
        self.assertNotIn("お手本", detail)
        self.assertEqual([n.key for n in view.practice.score], [60, 62])

    def test_loaded_score_can_be_a_reference_before_first_attempt(self):
        import score_project

        self.panel.update_board(self.data)
        self.panel.mimic.invoke()
        view = self.view
        notes = ((5, 10, 63), (16, 8, 70))
        with patch("melody_view.filedialog.askopenfilename", return_value="demo.json"), \
             patch("score_project.read", return_value=(notes, score_project.DEFAULTS)):
            view.open_project()
        view.training.invoke("PCの譜面全体をお手本に")
        self.assertEqual([n.key for n in view.practice.reference], [63, 70])
        self.assertEqual(view.practice.reference[0].start, 0)
        self.assertFalse(view.practice.score)
        self.assertTrue(self.commands.empty())

    def test_single_note_cannot_be_an_interval_reference(self):
        self.finish_song([(0, 10, 57)])
        practice = self.view.practice
        practice.toggle.invoke()
        self.assertFalse(practice.reference)
        self.assertIn("2音", practice.status["text"])

    def test_reference_feedback_displays_worst_timing_and_count_mismatch(self):
        data = self.finish_song([(0, 10, 60), (15, 10, 62), (30, 15, 64)])
        practice = self.view.practice
        practice.toggle.invoke()
        listening = dict(data, tune=dict(phase=1, notes=[], frame=0))
        self.panel.update_board(listening)
        self.finish_song([(0, 10, 60), (20, 10, 62), (30, 15, 64)])
        status = practice.status["text"]
        self.assertIn("音程 100%", status)
        self.assertIn("リズム 83%", status)
        self.assertIn("2音目の入りが100ms遅い", status)
        self.panel.update_board(listening)
        self.finish_song([(0, 10, 60), (20, 10, 62)])
        status = practice.status["text"]
        self.assertIn("お手本3音", status)
        self.assertIn("今回2音", status)
        self.assertNotIn("リズム", status)
        self.assertNotIn("遅い", status)

    def test_note_keyboard_selection_and_bounds(self):
        data = self.finish_song([(0, 1, 60), (2, 1, 62), (4, 1, 64)])
        view = self.view

        def press(key, shift=False):
            self.assertTrue(view.window.bind(f"<{key}>"))
            self.assertEqual(view.navigate(SimpleNamespace(keysym=key, state=int(shift))), "break")
            return view.selection()

        self.assertEqual(press("Right"), (0, 0))
        self.assertEqual(press("Left"), (0, 0))
        self.assertEqual(press("Right"), (1, 1))
        self.assertEqual(press("End", True), (1, 2))
        self.assertEqual(press("Left", True), (1, 1))
        self.assertEqual(press("Home", True), (0, 1))
        view.clear_selection(None)
        self.assertIsNone(view.selection())
        self.assertEqual(press("Left"), (2, 2))
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.assertIsNone(press("Right"))
        self.assertTrue(self.commands.empty())

    def test_local_correction_preserves_reference_and_replay(self):
        notes = [(0, 10, 60), (12, 8, 62), (22, 3, 67)]
        data = self.finish_song(notes)
        view = self.view
        self.assertTrue(view.window.bind("<Up>"))
        self.click_note(1)
        view.edit_menu.menu.invoke("半音上げる")
        self.assertEqual(view.arrangement()[0].key, 63)
        self.assertIn("レ♯4", view.caption(0)[0])
        view.clear_selection(None)
        self.assertEqual([n.key for n in view.arrangement()], [60, 63, 67])
        self.assertIn("PCで編集", view.caption(0)[0])
        view.practice.toggle.invoke()
        self.assertEqual([n.key for n in view.practice.reference], [60, 62, 67])
        tune = dict(phase=2, notes=notes, frame=0, shift=0)
        self.panel.update_board(dict(data, tune=tune))
        self.assertEqual(view.displayed_notes(), notes)
        self.panel.update_board(data)
        self.assertEqual(view.displayed_notes()[1][2], 63)
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.finish_song(notes)
        self.assertFalse(view.editor.modified)
        self.assertEqual(view.arrangement()[1].key, 62)

    def test_split_selects_second_half_for_pitch_correction(self):
        self.finish_song([(1, 7, 60), (9, 1, 62)])
        self.click_note(0)
        view = self.view
        menu = view.edit_menu.menu
        menu.invoke("中央で二音に分ける")
        self.assertEqual(view.selection(), (1, 1))
        menu.invoke("半音上げる")
        view.clear_selection(None)
        self.assertEqual([n.key for n in view.arrangement()], [60, 61, 62])
        self.click_note(2)
        self.assertEqual(menu.entrycget("中央で二音に分ける", "state"), "disabled")

    def test_triplet_selects_three_parts_and_undo_restores_original(self):
        song = [(0, 4, 60), (5, 10, 61), (16, 2, 62)]
        self.finish_song(song)
        menu = self.view.edit_menu.menu
        self.click_note(2)
        self.assertEqual(menu.entrycget("三連符に分ける", "state"), "disabled")
        self.click_note(1)
        menu.invoke("三連符に分ける")
        self.assertEqual(self.view.selection(), (1, 3))
        self.assertEqual(self.view.displayed_notes()[1:4], ((5, 3, 61), (8, 4, 61), (12, 3, 61)))
        self.view.restore(False)
        self.assertEqual(self.view.selection(), (1, 1))
        self.assertEqual(self.view.displayed_notes(), tuple(song))

    def test_merge_reverse_selection_keeps_neighbor_index_valid(self):
        self.finish_song([(0, 25, 60), (26, 10, 62), (40, 3, 67)])
        self.click_note(1)
        self.click_note(0, extend=True)
        view = self.view
        view.edit_menu.menu.invoke("つないで一音にする")
        self.assertEqual(view.selection(), (0, 0))
        self.assertIn("0.72 秒", view.caption(0)[1])
        self.assertEqual(view.arrangement()[0].key, 60)
        self.click_note(1)
        self.assertEqual(view.arrangement()[0].key, 67)

    def test_rest_clears_selection_preventing_repeat_deletes(self):
        from score import midi_file, original

        self.finish_song([(0, 10, 60), (15, 7, 62), (23, 4, 64)])
        view = self.view
        self.assertTrue(view.window.bind("<Delete>"))
        self.click_note(0)
        menu = view.edit_menu.menu
        menu.invoke("休符にする")
        self.assertIsNone(view.selection())
        menu.invoke("休符にする")
        self.assertEqual(midi_file(view.arrangement()), midi_file(original([(15, 7, 62), (23, 4, 64)])))
        self.click_note(0)
        self.click_note(1, extend=True)
        self.assertEqual(menu.entrycget("休符にする", "state"), "disabled")

    def test_history_restores_selection_and_resets_on_new_song(self):
        data = self.finish_song([(0, 5, 60), (6, 5, 64), (11, 9, 67)])
        view = self.view
        self.assertTrue(view.window.bind("<Control-z>"))
        self.assertTrue(view.window.bind("<Control-y>"))
        self.click_note(2)
        self.click_note(1, extend=True)
        menu = view.edit_menu.menu
        menu.invoke("休符にする")
        self.assertEqual(len(view.displayed_notes()), 1)
        menu.invoke("元に戻す")
        self.assertEqual(view.selection(), (1, 2))
        menu.invoke("やり直す")
        self.assertIsNone(view.selection())
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.finish_song([(0, 10, 67)])
        self.assertEqual(menu.entrycget("元に戻す", "state"), "disabled")
        self.assertEqual(view.restore(False), "break")
        self.assertEqual(view.displayed_notes(), ((0, 10, 67),))

    @patch("score_player.MidiPort")
    def test_play_reference_uses_original_timing_pitch_and_unrelated_highlights(self, port):
        data = self.finish_song([(0, 10, 60), (10, 5, 62)])
        view = self.view
        practice = view.practice
        practice.listen.invoke()
        port.assert_not_called()
        practice.toggle.invoke()
        listening = dict(data, tune=dict(phase=1, notes=[], frame=0))
        self.panel.update_board(listening)
        practice.listen.invoke()
        port.assert_not_called()
        self.finish_song([(0, 12, 67), (13, 9, 69)])
        view.arrange.key_menu.invoke(14)
        view.arrange.speed_menu.invoke(0)
        view.arrange.menu.invoke("輪唱（2拍遅れ）")
        practice.listen.invoke()
        self.assertTrue(view.previewing_reference)
        self.assertIn("お手本", view.heading())
        self.assertEqual(view.player.ms_per_tick, 1)
        self.assertEqual([e.key for e in view.player.sequence if e.on], [60, 62])
        self.assertEqual(view.sheet.itemcget("note:0", "fill"), "#18705c")
        practice.listen.invoke()
        self.assertFalse(view.player.playing)
        practice.listen.invoke()
        self.panel.update_board(listening)
        self.assertFalse(view.player.playing)
        self.panel.update_board(dict(data, tune=dict(phase=3)))
        idle = dict(data, has_score=False)
        self.panel.update_board(idle)
        practice.listen.invoke()
        self.panel.update_board(idle)
        self.assertTrue(view.player.playing)
        practice.toggle.invoke()
        self.assertFalse(view.player.playing)
        self.assertFalse(view.previewing_reference)
        self.assertTrue(self.commands.empty())

    @patch("score_player.MidiPort")
    @patch("score_player.monotonic")
    def test_compare_uses_original_attempt_without_new_score_or_false_highlights(self, clock, port):
        data = self.finish_song([(2, 5, 60), (8, 5, 62)])
        view = self.view
        view.practice.toggle.invoke()
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        tune = dict(phase=2, notes=[(3, 8, 67), (12, 6, 69)], shift=0, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        self.panel.update_board(data)
        view.arrange.menu.invoke("逆行（終わりから）")
        clock.return_value = 0
        view.training.invoke("お手本と今回を聴き比べる")
        self.assertEqual([(e.tick, e.key) for e in view.player.sequence if e.on],
                         [(0, 60), (120, 62), (720, 67), (900, 69)])
        self.assertIn("お手本を再生中", view.heading())
        self.assertEqual(view.sheet.itemcget("note:0", "fill"), "#18705c")
        view.player.root.after_cancel(view.player.timer)
        clock.return_value = .72
        view.player.advance()
        self.assertIn("今回の鼻歌を再生中", view.heading())
        self.assertEqual(view.sheet.itemcget("note:0", "fill"), "#ae3940")
        view.training.invoke("聴き比べを停止")
        self.assertFalse(view.player.playing)
        self.assertFalse(view.comparing)
        self.assertEqual(view.practice.history.count, 1)
        self.assertTrue(self.commands.empty())

    @patch("score_player.MidiPort")
    def test_compare_requires_reference_and_successful_take(self, port):
        data = self.finish_song([(0, 5, 60), (5, 5, 62)])
        view = self.view
        view.training.invoke(2)
        view.practice.toggle.invoke()
        view.training.invoke(2)
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        self.panel.update_board(dict(data, tune=dict(phase=3)))
        self.panel.update_board(dict(data, has_score=False))
        self.assertEqual(view.training.entrycget(2, "state"), "disabled")
        view.toggle_comparison()
        self.finish_song([(0, 5, 60), (5, 5, 62)])  # replay after failed recording
        self.assertEqual(view.training.entrycget(2, "state"), "disabled")
        view.toggle_comparison()
        port.assert_not_called()

    @patch("score_player.MidiPort")
    def test_compare_matched_uses_guide_timing_and_ignores_one_pitch_error(self, port):
        song = [(1, 5, 60), (7, 4, 62), (12, 4, 64)]
        data = self.finish_song(song)
        view = self.view
        view.practice.toggle.invoke()
        label = "今回のキーと速さで聴き比べる"
        self.assertEqual(view.training.entrycget(label, "state"), "disabled")
        self.sing_take(data, [(3, 10, 65), (13, 8, 68), (25, 8, 69)])
        view.training.invoke(label)
        self.assertEqual([(e.tick, e.key) for e in view.player.sequence if e.on],
                         [(0, 65), (240, 67), (440, 69), (1100, 65), (1300, 68), (1540, 69)])
        view.training.invoke("聴き比べを停止")
        self.assertFalse(view.player.playing)
        self.assertEqual([n.key for n in view.practice.reference], [60, 62, 64])
        self.sing_take(data, song[:2])
        self.assertEqual(view.training.entrycget(label, "state"), "disabled")

    @patch("score_player.MidiPort")
    def test_loop_uses_pitch_hint_and_neighbors_then_stops_on_next_take(self, port):
        song = [(i*10, 8, 60+i) for i in range(5)]
        data = self.finish_song(song)
        view = self.view
        view.practice.toggle.invoke()
        self.sing_take(data, [(i*10, 8, key) for i, key in enumerate((65, 66, 69, 68, 69))])
        self.assertIn("3音目", view.practice.status["text"])
        view.training.invoke("3音目とその前後を反復")
        self.assertEqual(view.player.period, 2120)
        onsets = [(e.tick, e.key) for e in view.player.sequence if e.on]
        self.assertEqual(onsets, [(500, 61), (700, 62), (900, 63),
                                  (1560, 66), (1760, 69), (1960, 68)])
        view.training.invoke("反復を停止")
        self.assertFalse(view.player.playing)
        view.training.invoke("3音目とその前後を反復")
        self.sing_take(data, song)
        self.assertFalse(view.player.playing)
        self.assertEqual(view.training.entrycget("音程のずれた所を反復", "state"), "disabled")

    def test_feedback_points_to_outlier_after_removing_key_change(self):
        data = self.finish_song([(0, 10, 60), (15, 10, 62), (25, 12, 64)])
        practice = self.view.practice
        practice.toggle.invoke()
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        self.finish_song([(0, 10, 65), (15, 10, 66), (25, 12, 69)])
        self.assertIn("2音目が半音低い", practice.status["text"])
        self.assertIn("リズム 100%", practice.status["text"])
        practice.toggle.invoke()
        self.assertNotIn("低い", practice.status["text"])

    def test_suggested_key_all_or_selected_with_undo(self):
        song = [(0, 12, 60), (12, 1, 61), (13, 11, 64), (24, 10, 67), (34, 12, 60)]
        self.finish_song(song)
        view = self.view
        menu = view.edit_menu.scales
        self.assertIn("C メジャー", menu.entrycget(0, "label"))
        menu.invoke(0)
        self.assertIsNone(view.selection())
        self.assertEqual([n.key for n in view.arrangement()], [60, 60, 64, 67, 60])
        view.restore(False)
        self.assertEqual(view.displayed_notes(), tuple(song))
        self.click_note(2)
        view.edit_menu.modes[1].invoke("C マイナー")
        self.assertEqual(view.displayed_notes()[2][2], 63)
        self.assertEqual(view.displayed_notes()[1][2], 61)

    def test_csv_save_uses_selected_snapshot_and_handles_cancel_and_error(self):
        self.finish_song([(0, 3, 62), (10, 4, 60)])
        view = self.view
        self.click_note(1)
        view.arrange.key_menu.invoke(13)
        view.arrange.speed_menu.invoke(0)
        view.arrange.menu.invoke("輪唱（2拍遅れ）")

        def choose(**kwargs):
            self.assertEqual(kwargs["defaultextension"], ".csv")
            view.arrange.reset()
            return "demo.csv"

        with patch("melody_view.filedialog.asksaveasfilename", side_effect=choose) as dialog, \
             patch("score_project.write") as write:
            view.files.invoke("演奏データをCSVで保存…")
            rows = write.call_args.args[1].decode("utf-8-sig").splitlines()
            self.assertEqual(rows[1:], ["主旋律,ド♯4,61,0.000,160.000", "輪唱,ド♯4,61,2000.000,160.000"])
            write.reset_mock()
            dialog.side_effect = None
            dialog.return_value = ""
            view.files.invoke(3)
            write.assert_not_called()
            dialog.return_value = "demo.csv"
            write.side_effect = OSError("test")
            with patch("melody_view.messagebox.showerror") as error:
                view.files.invoke(3)
                error.assert_called_once()
            self.panel.update_board({})
            self.assertEqual(view.files.entrycget(3, "state"), "disabled")

    def test_srt_follows_pitch_tempo_and_rests_but_skips_backing_and_unselected_notes(self):
        self.finish_song([(0, 3, 60), (5, 5, 62), (15, 10, 64)])
        self.click_note(1)
        self.click_note(2, extend=True)
        view = self.view
        view.arrange.speed_menu.invoke(0)
        view.arrange.key_menu.invoke(13)
        view.arrange.menu.invoke("輪唱（2拍遅れ）")
        view.arrange.menu.invoke("コード伴奏")
        with patch("melody_view.filedialog.asksaveasfilename", return_value="demo.srt") as save, \
             patch("score_project.write") as write:
            view.files.invoke("主旋律の音名をSRT字幕で保存…")
            self.assertEqual(save.call_args.kwargs["defaultextension"], ".srt")
            self.assertEqual(write.call_args.args[1].decode("utf-8").splitlines(), [
                "1", "00:00:00,000 --> 00:00:00,200", "レ♯4", "",
                "2", "00:00:00,400 --> 00:00:00,800", "ファ4", ""])

    def test_rehearsal_wav_exports_selected_arrangement_only(self):
        from score_wav import rehearsal_wav

        self.finish_song([(0, 5, 64), (6, 10, 67)])
        self.click_note(1)
        view = self.view
        view.arrange.speed_menu.invoke(0)
        view.arrange.menu.invoke("コード伴奏")
        expected = rehearsal_wav(view.arrangement(), 50)
        with patch("melody_view.filedialog.asksaveasfilename", return_value="demo.wav"), \
             patch("score_project.write") as write:
            view.files.invoke("練習用WAVを保存（左に主旋律・右に輪唱と伴奏）…")
            write.assert_called_once_with(ANY, expected)
            self.panel.update_board({})
            self.assertEqual(view.files.entrycget(4, "state"), "disabled")

    def test_wav_export_takes_a_snapshot_without_rehearsal_clicks(self):
        from score_wav import render_wav

        self.finish_song([(0, 5, 64), (6, 10, 67)])
        self.click_note(1)
        view = self.view
        view.arrange.speed_menu.invoke(0)
        view.arrange.key_menu.invoke(14)
        for option in ("輪唱（2拍遅れ）", "コード伴奏", "繰り返し試聴", "試聴に4拍の合図とメトロノーム"):
            view.arrange.menu.invoke(option)
        expected = render_wav(view.arrangement(), speed=50)

        def choose(**kwargs):
            self.assertEqual(kwargs["defaultextension"], ".wav")
            view.arrange.reset()  # simulate a change during the file dialog
            return "demo.wav"

        with patch("melody_view.filedialog.asksaveasfilename", side_effect=choose), \
             patch("score_project.write") as write:
            view.wav_save.invoke()
            write.assert_called_once_with(ANY, expected)
        with patch("melody_view.filedialog.asksaveasfilename", return_value="") as dialog, \
             patch("melody_view.render_wav") as encode:
            view.wav_save.invoke()
            self.panel.update_board({})
            view.wav_save.invoke()
            dialog.assert_called_once()
            encode.assert_not_called()

    def test_insert_from_piano_roll_position(self):
        self.finish_song([(0, 6, 60), (19, 3, 66)])
        view = self.view
        self.assertTrue(view.sheet.bind("<Control-Button-1>"))
        left, right, top, _, high, row = view.staff
        event = SimpleNamespace(x=left+(right-left)*14.5/250, y=top+(high-62+.5)*row)
        view.insert_note(event)
        self.assertEqual(view.selection(), (1, 1))
        self.assertEqual(view.displayed_notes()[1], (14, 5, 62))
        view.insert_note(event)
        view.insert_note(SimpleNamespace(x=0, y=0))
        view.restore(False)
        self.assertIsNone(view.selection())
        self.assertEqual(len(view.displayed_notes()), 2)
        self.assertTrue(self.commands.empty())

    def test_articulation_requires_selection_and_refreshes_after_edit(self):
        self.finish_song([(0, 4, 60), (10, 5, 62)])
        menu = self.view.edit_menu.phrase
        self.assertEqual(menu.entrycget(1, "state"), "disabled")
        self.click_note(0)
        self.assertEqual(menu.entrycget(0, "state"), "disabled")
        self.click_note(1, extend=True)
        menu.invoke("レガート（次の音まで伸ばす）")
        self.assertEqual(self.view.displayed_notes()[0], (0, 10, 60))
        self.assertEqual(menu.entrycget(0, "state"), "disabled")
        menu.invoke("スタッカート（半分の長さ）")
        self.assertEqual(self.view.displayed_notes(), ((0, 5, 60), (10, 3, 62)))
        self.assertTrue(self.commands.empty())

    def test_move_phrase_in_time_until_boundary(self):
        self.finish_song([(0, 3, 60), (4, 7, 62), (14, 4, 67)])
        view = self.view
        self.assertTrue(view.window.bind("<Control-Left>"))
        self.click_note(2)
        self.click_note(1, extend=True)
        menu = view.edit_menu.menu
        menu.invoke("20ms 前へ")
        self.assertEqual(view.displayed_notes()[1:], ((3, 7, 62), (13, 4, 67)))
        self.assertEqual(menu.entrycget("20ms 前へ", "state"), "disabled")
        menu.invoke("20ms 後ろへ")
        self.assertFalse(view.editor.modified)

    def test_resize_updates_duration_and_menu_bounds(self):
        self.finish_song([(12, 1, 60), (14, 7, 64)])
        view = self.view
        self.assertTrue(view.window.bind("<Control-Up>"))
        self.click_note(0)
        menu = view.edit_menu.menu
        self.assertEqual(menu.entrycget("20ms 短く", "state"), "disabled")
        menu.invoke("20ms 長く")
        self.assertIn("長さ 0.04 秒", view.caption(0)[1])
        self.assertEqual(menu.entrycget("20ms 長く", "state"), "disabled")
        self.assertEqual(view.arrangement()[0].end, 40)

    def test_trill_alternates_within_one_safe_note(self):
        song = [(0, 11, 60), (11, 12, 114), (24, 27, 113), (51, 5, 64)]
        self.finish_song(song)
        view = self.view
        menu = view.edit_menu.menu
        label = "トリル（全音上と交互に）"
        for index in (0, 1):
            self.click_note(index)
            self.assertEqual(menu.entrycget(label, "state"), "disabled")
        self.click_note(2)
        menu.invoke(label)
        part = view.displayed_notes()[2:-1]
        self.assertEqual(view.selection(), (2, 6))
        self.assertEqual([k for _, _, k in part], [113, 115, 113, 115, 113])
        self.assertEqual(part[0][0], 24)
        self.assertEqual(sum(part[-1][:2]), 51)
        self.assertEqual(sum(length for _, length, _ in part), 27)
        self.assertTrue(all(length >= 4 for _, length, _ in part))
        view.restore(False)
        self.assertEqual(view.displayed_notes(), tuple(song))

    def test_passing_tones_only_fill_short_gaps_inside_selection(self):
        song = [(0, 4, 50), (8, 4, 60), (16, 5, 67), (36, 5, 61),
                (45, 5, 63), (53, 4, 70), (73, 4, 65), (81, 4, 71)]
        self.finish_song(song)
        self.click_note(1)
        self.click_note(6, extend=True)
        view = self.view
        label = "音が跳ぶ所の短い休符に経過音を入れる"
        view.edit_menu.phrase.invoke(label)
        expected = song[:2] + [(12, 4, 63), song[2], (21, 15, 64)] + song[3:]
        self.assertEqual(view.displayed_notes(), tuple(expected))
        self.assertEqual(view.selection(), (1, 8))
        self.assertEqual(view.edit_menu.phrase.entrycget(label, "state"), "disabled")
        view.restore(False)
        self.assertEqual(view.displayed_notes(), tuple(song))
        self.assertEqual(view.selection(), (1, 6))

    def test_pitch_transfer_preserves_target_timing_and_is_local_to_score(self):
        song = [(0, 6, 60), (7, 6, 62), (19, 7, 64), (30, 5, 65)]
        data = self.finish_song(song)
        self.click_note(1)
        self.click_note(0, extend=True)
        view = self.view
        menu = view.edit_menu.transfer
        menu.invoke("高さをコピー")
        self.click_note(2)
        self.assertEqual(menu.entrycget(1, "state"), "disabled")
        self.click_note(3, extend=True)
        menu.invoke("高さを貼り付け（2音）")
        self.assertEqual(view.displayed_notes()[2:], ((19, 7, 60), (30, 5, 62)))
        self.assertEqual(menu.entrycget(1, "state"), "disabled")
        view.restore(False)
        self.assertEqual(view.displayed_notes(), tuple(song))
        self.assertEqual(menu.entrycget(1, "state"), "normal")
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.finish_song(song)
        self.click_note(2)
        self.click_note(3, extend=True)
        self.assertEqual(menu.entrycget(1, "state"), "disabled")

    def test_crop_rebases_selection_and_preserves_rests_and_undo(self):
        song = [(0, 2, 60), (7, 6, 62), (19, 7, 64), (30, 5, 65)]
        self.finish_song(song)
        self.click_note(2)
        self.click_note(1, extend=True)
        view = self.view
        label = "選択区間だけを残して先頭へ"
        view.edit_menu.menu.invoke(label)
        self.assertEqual(view.displayed_notes(), ((0, 6, 62), (12, 7, 64)))
        self.assertEqual(view.selection(), (0, 1))
        self.assertEqual(view.edit_menu.menu.entrycget(label, "state"), "disabled")
        view.restore(False)
        self.assertEqual(view.displayed_notes(), tuple(song))
        self.assertEqual(view.selection(), (1, 2))
        self.assertTrue(self.commands.empty())

    def test_duplicate_can_be_edited_and_exported_independently(self):
        self.finish_song([(0, 3, 60), (5, 8, 64)])
        self.click_note(0)
        self.click_note(1, extend=True)
        view = self.view
        menu = view.edit_menu.menu
        menu.invoke("選択区間を直後に複製")
        menu.invoke("半音上げる")
        self.assertEqual(view.selection(), (2, 3))
        view.clear_selection(None)
        self.assertEqual([n.key for n in view.arrangement()], [60, 64, 61, 65])

    def test_outlier_count_tracks_selection_and_undo(self):
        self.finish_song([(0, 12, 60), (12, 5, 67), (17, 10, 60)])
        menu = self.view.edit_menu.menu
        self.click_note(1)
        self.assertEqual(menu.entrycget("同音に挟まれた短音を補正（0音）", "state"), "disabled")
        self.view.clear_selection(None)
        menu.invoke("同音に挟まれた短音を補正（1音）")
        self.assertEqual(self.view.displayed_notes(), ((0, 27, 60),))
        self.assertIsNone(self.view.selection())
        self.view.restore(False)
        self.assertEqual(menu.entrycget("同音に挟まれた短音を補正（1音）", "state"), "normal")

    def test_octave_suggestion_reports_count_and_is_reversible(self):
        self.finish_song([(0, 8, 60), (8, 10, 72), (19, 4, 61)])
        view = self.view
        menu = view.edit_menu.menu
        menu.invoke("オクターブ飛びを補正（1音）")
        self.assertEqual([n.key for n in view.arrangement()], [60, 60, 61])
        self.assertEqual(menu.entrycget("オクターブ飛びを補正（0音）", "state"), "disabled")
        view.restore(False)
        self.assertEqual(view.arrangement()[1].key, 72)

    def test_project_reopens_all_notes_before_first_song(self):
        self.finish_song([(0, 10, 60), (15, 10, 62)])
        view = self.view
        self.click_note(1)
        view.edit_menu.menu.invoke("半音上げる")
        view.arrange.key_menu.invoke(14)
        with patch("melody_view.filedialog.asksaveasfilename", return_value="demo.json"), \
             patch("score_project.write") as write:
            view.files.invoke(1)
        self.panel.update_board({})
        self.panel.update_board(self.data)
        view.arrange.reset()
        import score_project
        with patch("melody_view.filedialog.askopenfilename", return_value="demo.json"), \
             patch("score_project.read", return_value=score_project.decode(write.call_args.args[1])):
            view.files.invoke(0)
        self.assertTrue(view.editable())
        self.assertIsNone(view.selection())
        self.assertEqual([n.key for n in view.arrangement()], [62, 65])
        self.assertFalse(view.notes)
        self.assertEqual(view.replay["state"], "disabled")
        self.assertTrue(self.commands.empty())

    def test_invalid_project_does_not_overwrite_score(self):
        self.finish_song([(5, 12, 64)])
        with patch("melody_view.filedialog.askopenfilename", return_value="demo.json"), \
             patch("score_project.read", side_effect=ValueError), \
             patch("melody_view.messagebox.showerror") as error:
            self.view.open_project()
            error.assert_called_once()
        self.assertFalse(self.view.loaded)
        self.assertEqual(self.view.displayed_notes(), ((5, 12, 64),))

    def test_swing_follows_grid_and_reset(self):
        self.finish_song([(0, 12, 60), (12, 13, 64)])
        view = self.view
        view.arrange.grid_menu.invoke("8分音符")
        view.arrange.menu.invoke("スウィング（裏拍を遅らせる）")
        self.assertEqual(view.arrangement()[1].start, 333)
        self.assertTrue(view.arrange.settings()["swing"])
        view.arrange.reset()
        self.assertEqual(view.arrangement()[1].start, 240)

    @patch("score_controls.monotonic")
    def test_tempo_taps_ignore_repeat_jitter_and_long_gaps(self, clock):
        self.finish_song([(0, 8, 60), (8, 8, 64)])
        view = self.view
        self.assertTrue(view.window.bind("<KeyPress-t>"))
        event = SimpleNamespace(keysym="T")

        def tap(timestamp):
            clock.return_value = timestamp
            view.shortcut(event)
            clock.return_value = timestamp+.3
            view.shortcut(event)
            view.release(event)

        tap(0)
        self.assertEqual(list(view.arrange.taps), [0])
        tap(.4)
        tap(.42)
        tap(1.1)
        tap(1.5)
        self.assertEqual(view.arrange.speed.get(), 125)
        self.assertIn("150 BPM", view.arrange.summary.get())
        self.assertEqual(view.arrange.settings()["speed"], 125)
        tap(10)
        self.assertEqual(list(view.arrange.taps), [10])
        self.assertEqual(view.arrange.speed.get(), 125)
        tap(11)
        self.assertEqual(view.arrange.speed.get(), 50)
        self.assertTrue(self.commands.empty())

    def test_file_menu_exports_only_selected_part_with_its_canon(self):
        self.finish_song([(0, 5, 60), (5, 5, 62)])
        self.click_note(1)
        self.view.arrange.menu.invoke("輪唱（2拍遅れ）")
        with patch("melody_view.filedialog.asksaveasfilename", return_value="demo.mid"), \
             patch("score_project.write") as write:
            self.view.files.invoke("声部別のMIDIを保存…")
            data = write.call_args.args[1]
            self.assertEqual(data[8:12], bytes.fromhex("0001 0003"))
            self.assertIn(b"Melody", data)
            self.assertIn(b"Canon", data)
            self.assertNotIn(bytes.fromhex("903c50"), data)
            self.assertIn(bytes.fromhex("903e50"), data)

    @patch("score_player.MidiPort")
    def test_pause_shortcut_ignores_repeat_and_clears_on_recording(self, port):
        data = self.finish_song([(0, 40, 60)])
        view = self.view
        view.preview.invoke()
        event = SimpleNamespace(keysym="P")
        view.shortcut(event)
        view.shortcut(event)
        view.release(event)
        self.assertTrue(view.player.paused)
        self.assertIn("一時停止", view.heading())
        view.transport.invoke("続きから再開")
        self.assertFalse(view.player.paused)
        view.transport.invoke("一時停止")
        self.panel.update_board(dict(data, tune=dict(phase=1, hz=0, notes=[], frame=0)))
        self.assertFalse(view.player.playing)
        self.assertFalse(view.player.paused)
        self.assertEqual(view.transport.entrycget(0, "state"), "disabled")
        self.assertTrue(self.commands.empty())

    def test_reference_overlay_never_changes_audio_or_selection(self):
        data = self.finish_song([(0, 10, 60), (14, 6, 62)])
        view = self.view
        view.practice.toggle.invoke()
        self.panel.update_board(dict(data, tune=dict(phase=1, notes=[], frame=0)))
        self.finish_song([(0, 10, 67), (14, 6, 68)])
        before = view.arrangement()
        view.training.invoke("お手本の輪郭を重ねる")
        self.assertEqual(len(view.sheet.find_withtag("reference")), 2)
        self.assertEqual(view.arrangement(), before)
        self.click_note(1)
        self.assertEqual(view.selection(), (1, 1))
        view.training.invoke("お手本の輪郭を重ねる")
        self.assertFalse(view.sheet.find_withtag("reference"))
        view.training.invoke("お手本の輪郭を重ねる")
        view.practice.toggle.invoke()
        self.assertFalse(view.sheet.find_withtag("reference"))

    @patch("score_player.MidiPort")
    def test_practice_best_and_change_ignore_preview_and_replay(self, port):
        song = [(0, 10, 60), (15, 10, 62)]
        data = self.finish_song(song)
        view = self.view
        practice = view.practice
        practice.toggle.invoke()
        listening = dict(data, tune=dict(phase=1, notes=[], frame=0))
        def sing(notes):
            self.panel.update_board(listening)
            tune = dict(phase=2, notes=notes, shift=0, frame=0)
            self.panel.update_board(dict(data, tune=tune))
            self.panel.update_board(data)

        sing([(0, 10, 60), (15, 10, 63)])
        self.assertIn("練習 1回", practice.status["text"])
        self.assertNotIn("前回比", practice.status["text"])
        sing(song)
        self.finish_song(song)  # replay without a new recording
        view.preview.invoke()
        view.stop.invoke()
        self.assertIn("練習 2回", practice.status["text"])
        self.assertIn("音程ベスト 100%", practice.status["text"])
        self.assertIn("前回比 +25 ポイント", practice.status["text"])
        practice.toggle.invoke()
        self.assertNotIn("ベスト", practice.status["text"])
        self.assertEqual(practice.history.count, 0)

    @patch("score_player.MidiPort")
    def test_best_take_keeps_first_highest_until_reference_change_or_disconnect(self, port):
        song = [(0, 10, 60), (15, 10, 62)]
        data = self.finish_song(song)
        view = self.view
        view.practice.toggle.invoke()
        self.sing_take(data, [(0, 10, 60), (15, 10, 66)])
        self.assertEqual(view.training.entrycget("ベストの鼻歌を聴く（音程 0%）", "state"), "normal")
        self.sing_take(data, [(0, 10, 64), (15, 10, 66)])
        self.sing_take(data, song)
        self.sing_take(data, [(0, 10, 60), (15, 10, 63)])
        view.training.invoke("ベストの鼻歌を聴く（音程 100%）")
        self.assertEqual([e.key for e in view.player.sequence if e.on], [64, 66])
        self.assertIn("ベスト", view.heading())
        self.assertEqual(view.practice.history.count, 4)
        self.assertEqual(view.sheet.itemcget("note:0", "fill"), "#18705c")
        view.training.invoke("ベストの試聴を停止")
        self.assertFalse(view.player.playing)
        view.practice.toggle.invoke()
        self.assertEqual(view.training.entrycget("ベストの鼻歌を聴く", "state"), "disabled")
        view.practice.toggle.invoke()
        self.sing_take(data, song)
        self.assertTrue(view.practice.history.best_take)
        self.panel.update_board({})
        self.assertFalse(view.practice.history.best_take)

    def test_score_shortcuts(self):
        panel, view = self.panel, self.view
        panel.update_board(self.data)
        panel.mimic.invoke()
        space, replay = SimpleNamespace(keysym="space"), SimpleNamespace(keysym="R")
        self.assertTrue(view.window.bind("<KeyPress-r>"))
        self.assertTrue(view.start.bind("<KeyPress-space>"))

        def press_twice(key):
            self.assertEqual(view.shortcut(key), "break")
            view.shortcut(key)
            view.release(key)

        press_twice(space)
        press_twice(replay)
        self.assertTrue(self.commands.empty())  # mic off and no score
        data = dict(self.data, mic=True, has_score=True)
        panel.update_board(data)
        press_twice(space)
        self.assertEqual(self.commands.get_nowait(), ("mimic", True))
        for phase in (1, 2):
            panel.update_board(dict(data, tune=dict(phase=phase, notes=[], frame=0)))
            press_twice(replay)
            press_twice(space)
            self.assertEqual(self.commands.get_nowait(), ("mimic", False))
        panel.update_board(data)
        press_twice(replay)
        self.assertEqual(self.commands.get_nowait(), ("reprise", True))
        panel.update_board({})
        press_twice(space)
        press_twice(replay)
        self.assertTrue(self.commands.empty())

    def test_cents_follow_live_pitch_only(self):
        data = dict(self.data, mic=True)
        self.panel.update_board(data)
        self.panel.mimic.invoke()
        sheet = self.view.sheet
        sheet.winfo_width = lambda: 940
        sheet.winfo_height = lambda: 520

        def labels(phase, hz):
            tune = dict(phase=phase, hz=hz, frame=0, shift=0, notes=[(0, 10, 69)])
            self.panel.update_board(dict(data, tune=tune))
            return [sheet.itemcget(i, "text") for i in sheet.find_all() if sheet.type(i) == "text"]

        for hz, diff in ((440, "±0"), (442, "+8"), (438, "-8"), (880, "±0")):
            self.assertIn(f"{hz} Hz　{diff} セント", labels(1, hz))
        self.assertNotIn("セント", "".join(labels(1, 0)))
        playing = labels(2, 440)
        self.assertIn("約 440 Hz", playing)
        self.assertNotIn("セント", "".join(playing))

    def test_original_range_after_playback(self):
        data = dict(self.data, mic=True, has_score=True)
        notes = [(0, 5, 60), (10, 5, 55), (15, 5, 67)]
        tune = dict(phase=2, notes=notes, shift=4, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        self.panel.update_board(data)
        self.assertIn("ソ3 〜 ソ4", self.view.caption(0)[1])
        self.panel.update_board(dict(data, tune=dict(tune, notes=notes[:1])))
        self.panel.update_board(dict(data, mic=False))
        detail = self.view.caption(0)[1]
        self.assertIn("ド4", detail)
        self.assertNotIn("〜", detail)
        self.assertIn("マイクはオフ", detail)
        self.panel.update_board(dict(data, has_score=False))
        self.assertNotIn("音域", self.view.caption(0)[1])
        self.panel.update_board({})
        self.assertNotIn("音域", self.view.caption(0)[1])

    def test_playback_counts_clipped_notes_only(self):
        data = dict(self.data, mic=True, has_score=True)
        shift = 4
        notes = [(0, 5, 55), (5, 5, 71)]  # exactly 59 and 75 after shifting
        tune = dict(phase=2, notes=notes, shift=shift, frame=0)
        self.panel.update_board(dict(data, tune=tune))
        detail = self.view.caption(shift)[1]
        self.assertIn("移調 +4 半音", detail)
        self.assertNotIn("調整", detail)
        wide = notes + [(10, 5, 54), (15, 5, 72), (20, 5, 54)]
        self.panel.update_board(dict(data, tune=dict(tune, notes=wide)))
        detail = self.view.caption(shift)[1]
        self.assertIn("移調 +4 半音", detail)
        self.assertIn("3 音を歌える音域の端に調整", detail)
        self.panel.update_board(data)
        self.assertNotIn("調整", self.view.caption(0)[1])

    def test_controls_and_score(self):
        self.panel.update_board(dict(self.data, mimic=False))
        self.panel.mimic.invoke()
        self.assertIsNone(self.view.window)
        self.panel.update_board(self.data)
        self.panel.mimic.invoke()
        self.view.replay.invoke()
        self.assertTrue(self.commands.empty())
        self.view.start.invoke()
        self.assertEqual(self.commands.get_nowait(), ("mic", True))
        self.data.update(mic=True)
        self.panel.update_board(self.data)
        self.assertTrue(self.commands.empty())
        self.view.start.invoke()
        self.assertEqual(self.commands.get_nowait(), ("mimic", True))

        notes = [(0, 12, 57), (14, 7, 61)]
        tune = dict(phase=1, hz=220, notes=notes, shift=12, frame=20)
        self.view.sheet.winfo_width = lambda: 940
        self.view.sheet.winfo_height = lambda: 520
        self.panel.update_board(dict(self.data, tune=tune))
        self.view.start.invoke()
        self.view.stop.invoke()
        self.assertEqual(self.commands.get_nowait(), ("mimic", False))
        self.panel.update_board(dict(self.data, tune=dict(tune, phase=2, frame=3)))
        self.panel.update_board(dict(self.data, tune=None, has_score=True))
        self.assertEqual(self.view.notes, notes)
        self.view.replay.invoke()
        self.assertEqual(self.commands.get_nowait(), ("reprise", True))
        self.panel.update_board({})
        self.view.replay.invoke()
        self.view.start.invoke()
        self.assertTrue(self.commands.empty())

    def test_open_once_per_attempt(self):
        data = dict(self.data, mic=True, tune=dict(phase=1, hz=0, frame=0, notes=[]))
        self.panel.update_board(data)
        self.assertIsNone(self.view.window)  # Main panel is hidden.
        self.panel.update_board(self.data)
        with patch.object(self.panel, "can_show_melody", return_value=True):
            self.panel.update_board(data)
            self.view.close()
            self.panel.update_board(data)
            self.assertIsNone(self.view.window)
        self.panel.update_board(dict(self.data, tune=dict(phase=3)))
        self.panel.update_board(self.data)
        self.assertTrue(self.view.failed)
        self.assertTrue(self.commands.empty())

    def test_preserve_text_focus(self):
        panel = self.panel
        with patch.object(panel.root, "winfo_viewable", return_value=True), \
             patch.object(panel.root, "focus_get", return_value=panel.entry):
            self.assertTrue(panel.can_show_melody())
            panel.entry.insert(0, "歌って")
            self.assertFalse(panel.can_show_melody())
            panel.entry.delete(0, "end")
            panel.typing(None)
            self.assertFalse(panel.can_show_melody())


if __name__ == "__main__":
    unittest.main()
