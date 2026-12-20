"""Operator and projection surfaces with withdrawn Tk windows."""
from queue import Queue
import tkinter as tk
import unittest
from unittest.mock import patch

from panel import _Panel


class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        with patch.object(_Panel, "poll"):
            self.p = _Panel(self.root, Queue(), Queue())

    def test_timer_projection_preserves_captions_and_yields_to_games(self):
        p, view = self.p, self.p.captions
        self.assertTrue(p.entry.bind("<Control-k>"))
        view.update("一つ目")
        view.timer("残り 01:30")
        self.assertEqual(view.visible_text(), "一つ目")
        view.toggle_timer()
        view.window.withdraw()
        view.update("最新の字幕")
        self.assertEqual(view.body["text"], "残り 01:30")
        view.game("止まって")
        view.timer("一時停止 01:00")
        self.assertEqual(view.body["text"], "止まって")
        view.game("")
        self.assertEqual(view.body["text"], "一時停止 01:00")
        view.timer("", finished=True)
        self.assertIn("時間", view.body["text"])
        view.timer("残り 00:22")
        self.assertIsNone(view.timer_notice)
        view.timer("")
        self.assertEqual(view.body["text"], "最新の字幕")
        view.toggle_sensors()
        self.assertFalse(view.show_timer)
        view.toggle_timer()
        self.assertFalse(view.sensors)
        p.clear()
        self.assertFalse(view.show_timer)
        self.assertEqual(view.body["text"], "")

    def test_export_performance_never_overwrites_or_survives_clear(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        p = self.p
        self.assertTrue(p.entry.bind("<Control-s>"))
        with TemporaryDirectory() as folder, patch("panel.filedialog.asksaveasfilename") as choose:
            target = Path(folder) / "bell.wav"
            p.save_performance()
            choose.assert_not_called()
            p.events.put(("performance_wav", b"music"))
            p.poll()
            choose.return_value = ""
            self.assertEqual(p.save_performance(), "break")
            self.assertEqual(list(target.parent.iterdir()), [])
            choose.return_value = str(target)
            p.save_performance()
            p.events.put(("performance_wav", b"later"))
            p.poll()
            p.save_performance()
            self.assertEqual(target.read_bytes(), b"music")
            p.clear()
            p.events.put(("performance_wav", b"old"))
            p.poll()
            p.save_performance()
            self.assertEqual(choose.call_count, 3)

    def test_import_button_does_not_discard_draft_or_send_text(self):
        p = self.p
        self.assertTrue(p.entry.bind("<Control-o>"))
        with patch("panel.filedialog.askopenfilename", side_effect=["", "demo.wav"]) as choose:
            p.draft.set("編集している途中")
            p.open_recording()
            choose.assert_not_called()
            p.draft.set("")
            p.open_recording()
            self.assertTrue(p.commands.empty())
            p.open_recording()
            self.assertEqual(p.commands.get_nowait(), ("voice_file", "demo.wav"))
            self.assertTrue(p.commands.empty())

    def test_projection_only_shows_santa_and_clears_with_history(self):
        p = self.p
        self.assertTrue(self.root.bind("<F2>"))
        p.message("santa", "一言目")
        p.captions.toggle()
        p.captions.window.withdraw()
        p.message("user", "利用者の入力")
        p.message("info", "通信エラー")
        p.draft.set("下書き")
        self.assertEqual(p.captions.body["text"], "一言目")
        p.message("santa", "歌\n二行目")
        self.assertEqual(p.captions.body["text"], "歌\n二行目")
        p.clear()
        self.assertEqual(p.captions.body["text"], "")
        p.captions.toggle()
        self.assertIsNone(p.captions.window)
        self.assertEqual(p.draft.get(), "下書き")

    def test_search_cycles_within_current_messages_and_forgets_cleared_words(self):
        p = self.p
        p.message("user", "そりに乗ろう")
        p.message("santa", "そり\nそり")
        search = p.search
        search.show()
        search.query.set("そり")
        self.assertEqual(search.count["text"], "1 / 3")
        search.previous()
        self.assertEqual(search.count["text"], "3 / 3")
        search.next()
        self.assertEqual(search.index, 0)
        for _ in range(79):
            p.message("info", "次の話")
        self.assertEqual(len(search.matches), 2)
        p.message("info", "次の話")
        self.assertEqual(search.count["text"], "0件")
        p.clear()
        self.assertEqual(search.query.get(), "")
        self.assertFalse(p.log.tag_ranges("chosen"))

    def test_filtered_guide_uses_selected_phrase_not_unfiltered_index(self):
        guide = self.p.guide
        guide.show()
        guide.win.withdraw()
        guide.term.set("存在しないことば")
        guide.choose()
        self.assertEqual(self.p.draft.get(), "")
        self.assertIn("該当なし", guide.note["text"])
        guide.term.set("独り言　１０秒")
        self.assertEqual(guide.choices.size(), 1)
        guide.choose()
        self.assertEqual(self.p.draft.get(), "独り言の間隔を10秒にして")
        self.assertTrue(self.p.commands.empty())

    def test_rewind_one_example_at_a_time_without_losing_edits(self):
        from play_help import EXAMPLES
        p, guide = self.p, self.p.guide
        self.assertTrue(self.root.bind("<Control-F3>"))
        a, b, c = EXAMPLES[:3]
        guide.plan = [a, b, c]
        guide.next_example()
        p.draft.set("")
        guide.next_example()
        p.draft.set("内容を変えた")
        guide.previous_example()
        self.assertEqual(guide.used, [a, b])
        self.assertEqual(p.draft.get(), "内容を変えた")
        p.draft.set(b[1])
        guide.previous_example()
        self.assertEqual(guide.plan, [b, c])
        self.assertEqual(p.draft.get(), "")
        guide.previous_example()
        guide.previous_example()
        self.assertEqual(guide.plan, [a, b, c])
        guide.next_example()
        self.assertEqual(p.draft.get(), a[1])
        self.assertTrue(p.commands.empty())

    def test_f3_uses_registered_order_without_sending_or_overwriting(self):
        p = self.p
        g = p.guide
        self.assertTrue(self.root.bind("<F3>"))
        g.next_example()
        g.win.withdraw()
        for phrase in ("宝探しゲーム", "反応ゲーム", "記憶ゲーム"):
            g.term.set(phrase)
            g.register()
        g.undo()
        self.assertEqual(g.sequence.size(), 2)
        g.close()
        p.draft.set("下書き")
        g.next_example()
        self.assertEqual(p.draft.get(), "下書き")
        for phrase in ("宝探しゲーム", "反応ゲーム"):
            p.draft.set("")
            g.next_example()
            self.assertEqual(p.draft.get(), phrase)
        self.assertTrue(p.commands.empty())
        g.show()
        g.win.withdraw()
        g.register()
        self.assertEqual(len(g.plan), 1)
        p.clear()
        self.assertEqual(g.sequence.size(), 0)
        self.assertFalse(g.plan)
        self.assertEqual(p.draft.get(), "反応ゲーム")

    def test_game_overlay_keeps_inputs_private_and_restores_the_latest_caption(self):
        p = self.p
        view = p.captions
        view.game("今だ！")
        view.toggle()
        view.window.withdraw()
        p.message("user", "練習中の質問")
        p.message("info", "デバッグ情報")
        self.assertEqual(view.body["text"], "今だ！")
        view.game("成功！", True)
        view.update("ごほうびの歌")
        self.assertEqual(view.body["text"], "成功！")
        view.game("")
        self.assertIsNone(view.result_timer)
        self.assertEqual(view.body["text"], "ごほうびの歌")
        view.game("次のゲーム")
        p.clear()
        self.assertEqual(view.body["text"], "")

    def test_rewind_after_partial_or_complete_run_and_clear(self):
        p = self.p
        g = p.guide
        g.show()
        g.win.withdraw()
        for name in ("雪玉迷路", "ふりふりゲーム"):
            g.term.set(name)
            g.register()
        original = g.plan.copy()
        self.assertEqual(len(original), 2)
        g.next_example()
        g.restart.invoke()
        self.assertEqual(g.plan, original)
        g.next_example()
        self.assertEqual(p.draft.get(), "雪玉迷路")
        self.assertEqual(g.plan, original)
        for _ in range(2):
            p.draft.set("")
            g.next_example()
        self.assertFalse(g.plan)
        g.restart.invoke()
        g.undo()
        self.assertEqual(g.plan, original[:1])
        self.assertTrue(p.commands.empty())
        p.draft.set("")
        g.next_example()
        p.clear()
        g.rewind()
        self.assertEqual(g.plan, [])
        self.assertEqual(g.restart["state"], "disabled")

    def test_edit_last_voice_keeps_text_drafts_and_never_sends(self):
        p = self.p
        self.assertTrue(p.root.bind("<Control-r>"))
        p.events.put(("transcript", "雪の街"))
        p.events.put(("user", "キーボードの質問"))
        p.poll()
        p.draft.set("別の下書き")
        p.edit_transcript()
        self.assertEqual(p.draft.get(), "別の下書き")
        p.draft.set("")
        p.edit_transcript()
        self.assertEqual(p.draft.get(), "雪の街")
        self.assertEqual(p.entry.index("insert"), 3)
        self.assertTrue(p.commands.empty())
        p.draft.set("")
        p.clear()
        p.edit_transcript()
        self.assertFalse(p.draft.get())

    def test_reorder_one_duplicate_without_moving_used_examples(self):
        from play_help import EXAMPLES

        g = self.p.guide
        g.show()
        g.win.withdraw()
        a, b, c = EXAMPLES[:3]
        g.plan = [a, b, c, b]
        g.next_example()
        g.sequence.selection_set(2)
        g.change_order(1)
        self.assertEqual(g.plan, [b, c, b])
        g.change_order(-1)
        self.assertEqual(g.plan, [b, b, c])
        self.assertEqual(g.sequence.curselection(), (1,))
        g.change_order(0)
        self.assertEqual(g.plan, [b, c])
        self.assertEqual(self.p.draft.get(), a[1])
        g.rewind()
        self.assertEqual(g.plan, [a, b, c])
        self.assertTrue(self.p.commands.empty())

    def test_plan_file_excludes_draft_and_rejects_unknown_lines(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from play_help import EXAMPLES, decode_plan

        g = self.p.guide
        g.show()
        g.win.withdraw()
        self.p.draft.set("秘密の下書き")
        g.used = [EXAMPLES[1]]
        g.plan = [EXAMPLES[0], EXAMPLES[1]]
        original = g.used + g.plan
        with TemporaryDirectory() as folder:
            path = Path(folder) / "plan.json"
            with patch("play_help.filedialog.asksaveasfilename", return_value=path):
                g.export_plan()
            self.assertNotIn("秘密", path.read_text("utf8"))
            g.clear_plan()
            with patch("play_help.filedialog.askopenfilename", return_value=path):
                g.import_plan()
                self.assertEqual(g.plan, original)
                path.write_text('{"version":1,"examples":["unknown"]}', encoding="utf8")
                g.import_plan()
                self.assertEqual(g.plan, original)
            with self.assertRaises(ValueError):
                decode_plan(b"[" * 65537)
        self.assertEqual(self.p.draft.get(), "秘密の下書き")
        self.assertTrue(self.p.commands.empty())

    def test_sensor_projection_shows_only_allowlisted_data_and_yields_to_games(self):
        p, view = self.p, self.p.captions
        view.toggle_sensors()
        view.window.withdraw()
        self.assertIn("未接続", view.body["text"])
        view.sensor_sample(dict(light=90, mag=None, port="PRIVATE"))
        token = view.pending_sample
        view.sensor_sample(dict(light=124, temp=19, tilt=45, port="PRIVATE"))
        self.assertEqual(view.pending_sample, token)
        view.flush_sample()
        self.assertIn("124 / 255", view.body["text"])
        self.assertIn("45°", view.body["text"])
        self.assertIn("—", view.body["text"])
        self.assertNotIn("PRIVATE", view.body["text"])
        view.game("今！")
        view.sensor_sample(dict(light=41))
        view.update("お返事")
        self.assertEqual(view.body["text"], "今！")
        view.game("")
        self.assertIn("41 / 255", view.body["text"])
        view.toggle_sensors()
        self.assertEqual(view.body["text"], "お返事")
        view.close()
        self.assertIsNone(view.pending_sample)

    def test_long_song_fits_the_same_height(self):
        view = self.p.captions
        view.toggle()
        view.window.withdraw()
        with patch.object(view.window, "winfo_width", return_value=600), \
             patch.object(view.window, "winfo_height", return_value=320):
            view.update("メリークリスマス！")
            short = view.body.winfo_reqheight()
            view.update("サンタもんの長い歌詞です\n" * 8)
            self.assertGreater(short, 30)
            self.assertLessEqual(view.body.winfo_reqheight(), 224)

    def test_ctrl_f8_key_repeat_and_focus_loss(self):
        p = self.p
        p.hold_press(None)
        self.assertTrue(p.commands.empty())
        p.update_board(dict(mic=True, port="TEST"))
        for action, expected in ((p.listen_release, "send"), (p.focus_lost, "cancel")):
            p.hold_press(None)
            p.hold_press(None)
            p.listen_press(None)
            action(None)
            p.listen_release(None)
            self.assertEqual(p.commands.get_nowait(), ("hold", "begin"))
            self.assertEqual(p.commands.get_nowait(), ("hold", expected))
            self.assertTrue(p.commands.empty())
