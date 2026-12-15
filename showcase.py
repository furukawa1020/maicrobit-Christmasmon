"""実演の字幕と会話画面の補助操作。"""
import tkinter as tk


class Captions:
    """An independent projector window. Never mirror the operator's log."""

    def __init__(self, panel):
        self.panel = panel
        self.window = None
        self.line = ""

    def toggle(self, event=None):
        if self.window is not None:
            return self.close()
        win = self.window = tk.Toplevel(self.panel.root)
        win.title("サンタもん ｜ 字幕")
        win.geometry("840x470")
        win.minsize(360, 240)
        win.configure(bg="#10473e")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<F2>", self.close)
        win.bind("<Escape>", self.escape)
        win.bind("<F11>", self.fullscreen)
        tk.Label(win, text="サンタもん   /   SPARK GARAGE", bg="#10473e", fg="#ffd485",
                 font=self.panel.face(14, True)).pack(pady=14)
        self.body = tk.Label(win, text=self.line, justify="center", bg="#10473e", fg="white")
        self.body.place(relx=.5, rely=.53, anchor="center")
        win.bind("<Configure>", self.resize)
        return "break"

    def resize(self, event=None):
        win = self.window
        if not win or (event is not None and event.widget != win):
            return
        w, h = win.winfo_width(), win.winfo_height()
        if w < 100:
            return
        self.body.configure(wraplength=int(w * .9))
        low, high = 10, min(160, h // 4)
        while low < high:
            size = (low + high + 1) // 2
            self.body.configure(font=(self.panel.font, -size, "bold"))
            if self.body.winfo_reqheight() <= h * .70 and self.body.winfo_reqwidth() < w:
                low = size
            else:
                high = size - 1
        self.body.configure(font=(self.panel.font, -low, "bold"))

    def update(self, text):
        self.line = text
        if self.window is not None:
            self.body.configure(text=text)
            self.resize()

    def fullscreen(self, event=None):
        self.window.attributes("-fullscreen", not self.window.attributes("-fullscreen"))
        return "break"

    def escape(self, event=None):
        if self.window.attributes("-fullscreen"):
            return self.fullscreen()
        return self.close()

    def close(self, event=None):
        if self.window is not None:
            self.window.destroy()
            self.window = None
        return "break"
