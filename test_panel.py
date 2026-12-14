"""Panel interactions with a withdrawn Tk window and synthetic telemetry."""

from queue import Queue
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import patch

from board import Frame
from panel import _Panel


class PanelTests(unittest.TestCase):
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

    def test_keep_reading_position_then_follow_latest(self):
        p = self.panel
        for i in range(79):
            p.message("santa", f"歌{i}\n1番\n2番")
        self.assertEqual(p.log.yview()[1], 1.0)
        p.log.yview("42.0")
        for i in range(3):  # append, then expire two complete multi-line songs
            p.message("info", f"追加{i}")
            self.assertEqual(p.log.get("@0,0 linestart", "@0,0 lineend"), "歌10")
        self.assertEqual(len(p.message_lines), 80)
        self.assertEqual(p.log.get("2.0", "2.end"), "歌2")
        p.log.yview_moveto(1.0)
        p.message("user", "こんにちは")
        self.assertEqual(p.log.yview()[1], 1.0)

    def test_jump_to_unread_replies_and_clear_count(self):
        p = self.panel
        for i in range(12):
            p.message("user", str(i))
        p.log.yview_moveto(0)
        p.message("santa", "一つ目")
        p.message("santa", "歌\n歌詞")
        self.assertEqual(p.unread, 2)
        self.assertIn("2件", p.latest["text"])
        p.latest.invoke()
        self.assertEqual(p.log.yview()[1], 1.0)
        self.assertEqual(p.unread, 0)
        p.log.yview_moveto(0)
        p.message("info", "新しいお知らせ")
        self.assertEqual(p.unread, 1)
        p.clear()
        self.assertFalse(p.latest.place_info())
        self.assertEqual(p.unread, 0)

    def test_help_reuses_window_and_only_fills_empty_draft(self):
        p = self.panel
        self.assertTrue(p.root.bind("<F1>"))
        p.draft.set("書きかけ")
        p.guide.show()
        win = p.guide.win
        win.withdraw()
        p.guide.show()
        self.assertIs(p.guide.win, win)
        self.assertFalse(p.can_show_melody())
        p.guide.choose()
        self.assertEqual(p.draft.get(), "書きかけ")
        self.assertIn("下書き", p.guide.note["text"])
        p.draft.set("")
        p.guide.choices.selection_clear(0, "end")
        p.guide.choices.selection_set(1)
        p.guide.choose()
        self.assertIsNone(p.guide.win)
        self.assertEqual(p.draft.get(), "数当てゲーム")
        self.assertTrue(self.commands.empty())

    def test_too_long_draft_is_kept_until_edited(self):
        p = self.panel
        p.entry.insert(0, "声" * 221)
        p.send()
        self.assertTrue(self.commands.empty())
        self.assertEqual(p.entry.get(), "声" * 221)
        self.assertIn("220文字以内", p.entry_label["text"])
        self.assertIn("221", p.entry_label["text"])
        p.entry.delete(220, "end")
        self.assertNotIn("220文字以内", p.entry_label["text"])
        p.send()
        self.assertEqual(self.commands.get_nowait(), ("text", "声" * 220))
        self.assertEqual(p.entry.get(), "")

    def test_clear_discards_queued_lines_but_accepts_board_and_new_turn(self):
        from santa_chat import Chat
        p = self.panel
        c = Chat()
        c.events, c.commands = p.events, p.commands
        p.message("user", "古い質問")
        c.emit("santa", "クリア前の返事")
        c.emit("board", dict(port="TEST", mic=True))
        p.clear()
        c.commands.put(("text", "一度目の後"))
        p.clear()
        c.commands.put(("text", "新しい質問"))
        p.poll()
        self.assertEqual(p.board["port"], "TEST")
        self.assertFalse(p.message_lines)
        c.controls()
        p.poll()
        self.assertEqual(p.log.get("1.0", "end").strip(), "あなた\n新しい質問")
        self.assertEqual(len(p.message_lines), 1)

    def test_listen_uses_mic_state_even_during_warmup(self):
        p = self.panel
        for data in ({}, dict(port="TEST", mic=False), dict(port="TEST", mic=True), {}):
            p.update_board(data)
            p.listen.invoke()
            if data.get("mic"):
                self.assertEqual(self.commands.get_nowait(), ("listen", None))
            self.assertTrue(self.commands.empty())

    def test_entry_only_pauses_chatter_for_editing_keys(self):
        with patch("panel.monotonic", return_value=123.5):
            self.panel.typing(SimpleNamespace(char="", keysym="Left"))
            self.panel.typing(SimpleNamespace(char="さ", keysym="s"))
            self.panel.typing(SimpleNamespace(char="", keysym="Delete"))
        for _ in range(2):
            self.assertEqual(self.commands.get_nowait(), ("typing", 123.5))
        self.assertTrue(self.commands.empty())

    def test_failed_recognizer_disables_f8_without_disabling_mic_or_text(self):
        p = self.panel
        data = dict(port="TEST", mic=True)
        p.update_board(data)
        self.assertEqual(str(p.listen["state"]), "normal")
        p.events.put(("recognition", False))
        p.poll()
        self.assertIn("文字", p.auto_hint["text"])
        for message in ({}, data):
            p.update_board(message)
            p.listen.invoke()
        self.assertTrue(self.commands.empty())
        self.assertEqual(str(p.mic["state"]), "normal")
        p.draft.set("聞こえる？")
        p.send()
        self.assertEqual(self.commands.get_nowait(), ("text", "聞こえる？"))
        p.events.put(("recognition", True))
        p.poll()
        self.assertEqual(str(p.listen["state"]), "normal")

    def test_f8_respects_disabled_state_and_only_toggles_once_per_press(self):
        p = self.panel
        self.assertTrue(p.root.bind("<KeyPress-F8>"))
        self.assertTrue(p.root.bind("<KeyRelease-F8>"))
        p.listen_press(None)
        p.listen_release(None)
        self.assertTrue(self.commands.empty())
        p.update_board(dict(port="TEST", mic=True))
        p.entry.insert(0, "書きかけ")
        for _ in range(2):
            p.listen_press(None)
            p.listen_press(None)
            p.listen_release(None)
            self.assertEqual(self.commands.get_nowait(), ("listen", None))
            self.assertTrue(self.commands.empty())
        self.assertEqual(p.entry.get(), "書きかけ")

    def test_missing_magnetometer_is_distinct_from_zero(self):
        f = Frame(seq=1, flags=1, clip=0, light=0, temp=0, mood=0, shakes=0,
                  x=0, y=0, z=0, mx=3, my=4, mz=0, level=0, done=0,
                  threshold=250, audio=b"")
        for flags, x, y, expected in ((1, 3, 4, "—"), (33, 0, 0, "0 µT"), (33, 3, 4, "5 µT")):
            f.flags, f.mx, f.my = flags, x, y
            self.panel.update_board(f.panel("TEST"))
            self.assertEqual(self.panel.values["mag"]["text"], expected)

    def test_recall_preserves_draft_until_back_at_latest(self):
        p = self.panel
        for text in ("一問目", "二問目", "二問目"):
            p.draft.set(text)
            p.send()
            self.assertEqual(self.commands.get_nowait(), ("text", text))
        p.draft.set(" 下書き　")
        self.assertTrue(p.entry.bind("<Control-Up>"))
        self.assertTrue(p.entry.bind("<Control-Down>"))
        for step, expected in [(-1, "二問目"), (-1, "一問目"), (-1, "一問目"),
                               (1, "二問目"), (1, " 下書き　"), (1, " 下書き　")]:
            self.assertEqual(p.recall(step), "break")
            self.assertEqual(p.draft.get(), expected)
        self.assertTrue(self.commands.empty())

    def test_recall_is_limited_to_valid_typed_messages_and_erased_on_clear(self):
        p = self.panel
        for i in range(24):
            p.draft.set(str(i))
            p.send()
        p.message("user", "話しかけた内容")
        p.draft.set("字" * 221)
        p.send()
        self.assertEqual(list(p.sent_texts), list(map(str, range(4, 24))))
        p.recall(-1)
        self.assertEqual(p.draft.get(), "23")
        p.clear()
        p.recall(-1)
        self.assertEqual(p.draft.get(), "字" * 221)
        self.assertFalse(p.sent_texts)
        self.assertFalse(p.saved_draft)


if __name__ == "__main__":
    unittest.main()
