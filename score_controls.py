"""Controls for PC playback and export. The board always keeps the original song."""

import tkinter as tk


class ArrangementMenu(tk.Menubutton):
    def __init__(self, parent, panel, changed):
        super().__init__(parent, text="アレンジ ▾", font=panel.face(10, True), bg="white",
                         fg="#10473e", bd=0, cursor="hand2", padx=panel.px(12), pady=panel.px(6))
        self.changed = changed
        self.summary = tk.StringVar(self)
        self.menu = tk.Menu(self, tearoff=False)
        self.configure(menu=self.menu)
        self.speed = tk.IntVar(self, 100)
        self.speed_menu = tk.Menu(self.menu, tearoff=False)
        for speed in (50, 75, 100, 125, 150):
            self.speed_menu.add_radiobutton(label=f"{speed}%", value=speed, variable=self.speed,
                                            command=self.update_summary)
        self.menu.add_cascade(label="速さ", menu=self.speed_menu)
        self.update_summary()

    def update_summary(self):
        self.summary.set(f"{self.speed.get()}%")
        self.changed()
