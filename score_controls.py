"""Controls for PC playback and export. The board always keeps the original song."""

from collections import deque
from statistics import median
from time import monotonic
import tkinter as tk

from score import CANON_INTERVALS, PPQ, arrange
from score_project import DEFAULTS
from score_scales import thirds


class ArrangementMenu(tk.Menubutton):
    def __init__(self, parent, panel, changed):
        super().__init__(parent, text="アレンジ ▾", font=panel.face(10, True), bg="white",
                         fg="#10473e", bd=0, cursor="hand2", padx=panel.px(12), pady=panel.px(6))
        self.changed = changed
        self.summary = tk.StringVar(self)
        self.menu = tk.Menu(self, tearoff=False)
        self.configure(menu=self.menu)
        self.taps = deque(maxlen=5)
        self.speed = tk.IntVar(self, 100)
        self.speed_menu = tk.Menu(self.menu, tearoff=False)
        for speed in (50, 75, 100, 125, 150):
            self.speed_menu.add_radiobutton(label=f"{speed}%", value=speed, variable=self.speed,
                                            command=self.update_summary)
        self.speed_menu.add_separator()
        self.speed_menu.add_command(label="Tキーを拍に合わせて押す（60〜180 BPM）", command=self.tap)
        self.menu.add_cascade(label="速さ", menu=self.speed_menu)
        self.key = tk.IntVar(self, 0)
        self.key_menu = tk.Menu(self.menu, tearoff=False)
        for key in range(-12, 13):
            label = f"{key:+d} 半音" if key else "元のキー"
            self.key_menu.add_radiobutton(label=label, value=key, variable=self.key,
                                          columnbreak=key in (-4, 5), command=self.update_summary)
        self.menu.add_cascade(label="キー", menu=self.key_menu)
        self.grid = tk.IntVar(self, 0)
        self.grid_menu = tk.Menu(self.menu, tearoff=False)
        for label, grid in (("補正なし", 0), ("16分音符", PPQ//4), ("8分音符", PPQ//2)):
            self.grid_menu.add_radiobutton(label=label, value=grid, variable=self.grid,
                                           command=self.update_summary)
        self.menu.add_cascade(label="拍にそろえる", menu=self.grid_menu)
        self.swing = self.option("スウィング（裏拍を遅らせる）")
        self.reverse = self.option("逆行（終わりから）")
        self.canon = self.option("輪唱（2拍遅れ）", self.toggle_canon)
        self.canon_index = self.menu.index("end")
        self.canon_beats = tk.IntVar(self, DEFAULTS["canon_beats"])
        self.canon_menu = tk.Menu(self.menu, tearoff=False)
        for beats in range(1, 5):
            self.canon_menu.add_radiobutton(label=f"{beats}拍遅れ", value=beats,
                                            variable=self.canon_beats, command=self.enable_canon)
        self.menu.add_cascade(label="輪唱の遅れを選んでオン", menu=self.canon_menu)
        self.canon_interval = tk.IntVar(self, DEFAULTS["canon_interval"])
        self.interval_menu = tk.Menu(self.menu, tearoff=False)
        for interval, label in CANON_INTERVALS.items():
            self.interval_menu.add_radiobutton(label=label, value=interval,
                                               variable=self.canon_interval, command=self.enable_canon)
        self.menu.add_cascade(label="輪唱の高さを選んでオン", menu=self.interval_menu)
        self.harmony = tk.IntVar(self, 0)
        self.harmony_menu = tk.Menu(self.menu, tearoff=False)
        for value, label in ((0, "なし"), (1, "三度上"), (-1, "三度下")):
            self.harmony_menu.add_radiobutton(label=label, value=value, variable=self.harmony,
                                               command=self.toggle_harmony)
        self.menu.add_cascade(label="音階に合わせてハモる", menu=self.harmony_menu)
        self.chords = self.option("コード伴奏", self.toggle_chords)
        self.chord_beats = tk.IntVar(self, DEFAULTS["chord_beats"])
        self.chord_menu = tk.Menu(self.menu, tearoff=False)
        for beats in range(1, 5):
            self.chord_menu.add_radiobutton(label=f"{beats}拍ずつ", value=beats,
                                            variable=self.chord_beats, command=self.set_chord_span)
        self.menu.add_cascade(label="コードを替える拍数を選んでオン", menu=self.chord_menu)
        self.arpeggio = self.option("伴奏を分散和音にする", self.toggle_arpeggio)
        self.waltz = self.option("ワルツ伴奏（低音・和音・和音）", self.toggle_waltz)
        self.smooth = self.option("転回形で伴奏を滑らかにつなぐ", self.enable_chords)
        self.menu.add_separator()
        self.loop = self.option("繰り返し試聴")
        self.click = self.option("試聴に4拍の合図とメトロノーム")
        self.click_index = self.menu.index("end")
        self.menu.add_separator()
        self.menu.add_command(label="元の演奏に戻す", command=self.reset)
        self.refresh()

    def set_chord_span(self):
        if self.chord_beats.get() != 3:
            self.waltz.set(False)
        self.chords.set(True)
        self.update_summary()

    def toggle_arpeggio(self):
        if self.arpeggio.get():
            self.waltz.set(False)
        self.enable_chords()

    def toggle_waltz(self):
        if self.waltz.get():
            self.chord_beats.set(3)
            self.arpeggio.set(False)
            self.chords.set(True)
        self.update_summary()

    def toggle_chords(self):
        if not self.chords.get():
            self.arpeggio.set(False)
            self.waltz.set(False)
            self.smooth.set(False)
        self.update_summary()

    def enable_chords(self):
        if self.arpeggio.get() or self.smooth.get():
            self.chords.set(True)
        self.update_summary()

    def enable_canon(self):
        self.canon.set(True)
        self.toggle_canon()

    def toggle_canon(self):
        if self.canon.get():
            self.harmony.set(0)
        self.update_summary()

    def toggle_harmony(self):
        if self.harmony.get():
            self.canon.set(False)
        self.update_summary()

    def tap(self):
        now = monotonic()
        if self.taps:
            gap = now - self.taps[-1]
            if gap < .2:
                return
            if gap > 1.5:
                self.taps.clear()
        self.taps.append(now)
        if len(self.taps) == 1:
            self.summary.set("Tでもう1拍")
            return
        stamps = list(self.taps)
        seconds = median(b-a for a, b in zip(stamps, stamps[1:]))
        # One quarter at 100% takes half a second.
        self.speed.set(max(50, min(150, round(50 / seconds))))
        self.refresh()
        self.changed()

    def clear_taps(self):
        if self.taps:
            self.taps.clear()
            self.refresh()

    def settings(self):
        return {key: getattr(self, key).get() for key in DEFAULTS}

    def load(self, options):
        for key in DEFAULTS:
            getattr(self, key).set(options[key])
        self.update_summary()

    def reset(self):
        self.load(DEFAULTS)

    def option(self, label, command=None):
        enabled = tk.BooleanVar(self)
        self.menu.add_checkbutton(label=label, variable=enabled, command=command or self.update_summary)
        return enabled

    def apply(self, notes):
        melody = arrange(notes, semitones=self.key.get(), reverse=self.reverse.get(),
                         grid=self.grid.get(), canon=self.canon.get(), swing=self.swing.get(),
                         canon_beats=self.canon_beats.get(), canon_interval=self.canon_interval.get())
        return thirds(melody, self.harmony.get())

    def meter(self):
        return 3 if self.waltz.get() else 4

    def refresh(self):
        settings = [f"{self.speed.get()}% ({1.2*self.speed.get():g} BPM)"]
        if self.key.get():
            settings.append(f"{self.key.get():+d} 半音")
        if self.grid.get():
            settings.append(f"{4*PPQ//self.grid.get()}分")
        if self.swing.get():
            settings.append("スウィング")
        if self.reverse.get():
            settings.append("逆行")
        if self.harmony.get():
            settings.append("三度上" if self.harmony.get() > 0 else "三度下")
        canon = f"輪唱（{self.canon_beats.get()}拍遅れ）"
        self.menu.entryconfigure(self.canon_index, label=canon)
        if self.canon.get():
            settings.append(canon)
            if self.canon_interval.get():
                settings.append(CANON_INTERVALS[self.canon_interval.get()])
        if self.chords.get():
            style = self.style()
            settings.append(f"{style}（{self.chord_beats.get()}拍ずつ）")
            if self.smooth.get():
                settings.append("転回形")
        if self.loop.get():
            settings.append("反復")
        self.menu.entryconfigure(self.click_index, label=f"試聴に{self.meter()}拍の合図とメトロノーム")
        if self.click.get():
            settings.append(f"{self.meter()}拍の合図")
        self.summary.set("  ".join(settings))

    def style(self, sustained="伴奏"):
        if self.waltz.get():
            return "ワルツ"
        return "分散和音" if self.arpeggio.get() else sustained

    def update_summary(self):
        self.taps.clear()
        self.refresh()
        self.changed()
