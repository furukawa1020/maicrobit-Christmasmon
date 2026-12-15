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
