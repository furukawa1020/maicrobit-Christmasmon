"""Compare successive hummed phrases without saving recordings or using a model."""

import tkinter as tk

from score import original


def pitch_match(reference, attempt):
    """Weighted edit distance between semitone steps, independent of starting pitch."""
    def steps(notes):
        return [b.key - a.key for a, b in zip(notes, notes[1:])]

    target, sung = steps(reference), steps(attempt)
    if not target or not sung:
        return None
    # Missing or adding an interval costs four points. A near miss costs less.
    gap = 4
    row = [i*gap for i in range(len(sung)+1)]
    for i, expected in enumerate(target, 1):
        current = [i*gap]
        for j, actual in enumerate(sung, 1):
            change = min(gap, abs(actual-expected))
            current.append(min(row[j]+gap, current[-1]+gap, row[j-1]+change))
        row = current
    worst = gap * max(len(target), len(sung))
    return round(100 * (worst-row[-1]) / worst)


class Practice(tk.Frame):
    """Keep one reference score only while this window and board stay connected."""

    def __init__(self, window, panel, shortcut):
        super().__init__(window, bg=window["bg"], padx=panel.px(18))
        self.reference = self.score = ()
        self.attempted = False
        self.toggle = panel.button(self, "全体をお手本に", self.toggle_reference)
        self.toggle.bind("<KeyPress-space>", shortcut)
        self.toggle.pack(side="left", padx=(0, panel.px(9)))
        self.status = panel.label(self, "", 10, "#10473e", True)
        self.status.pack(side="left", fill="x", expand=True)

    def update_score(self, notes, phase, connected):
        self.score = tuple(original(notes))
        if not connected:
            self.reference = ()
            self.attempted = False
        elif phase == 1 and self.reference:
            self.attempted = True
        self.refresh()

    def toggle_reference(self):
        self.reference = () if self.reference else self.score
        self.attempted = False
        self.refresh()

    def refresh(self):
        self.toggle.configure(text="お手本を解除" if self.reference else "全体をお手本に",
                              state="normal" if self.reference or len(self.score) >= 2 else "disabled")
        self.status.configure(text=self.feedback())

    def feedback(self):
        if not self.reference:
            return "2音以上の曲をお手本にして、次の鼻歌とくらべよう。"
        if not self.attempted or not self.score:
            return f"お手本 {len(self.reference)}音　次の鼻歌は違うキーで歌ってもいいよ。"
        match = pitch_match(self.reference, self.score)
        if match is None:
            return "お手本とくらべるには2音以上で歌ってね。"
        return f"音程 {match}%"
