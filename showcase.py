"""実演の字幕と会話画面の補助操作。"""
import tkinter as tk


class HistorySearch:
    """Search the bounded Tk log, including lyrics; do not copy it to disk."""

    def __init__(self, panel):
        self.p, self.log = panel, panel.log
        self.bar = tk.Frame(self.log.master, bg="white")
        self.query = tk.StringVar(master=self.bar)
        self.field = tk.Entry(self.bar, textvariable=self.query, font=panel.face(11))
        self.field.pack(side="left", fill="x", expand=True)
        self.count = panel.label(self.bar, "", 10)
        self.count.pack(side="left", padx=5)
        for text, action in (("前", self.previous), ("次", self.next), ("閉じる", self.close)):
            panel.button(self.bar, text, action).pack(side="left")
        self.field.bind("<Return>", self.next)
        self.field.bind("<Shift-Return>", self.previous)
        self.field.bind("<Escape>", self.close)
        self.query.trace_add("write", lambda *_: self.refresh(True))
        self.log.tag_configure("result", background="#fff1c7")
        self.log.tag_configure("chosen", background="#ffd485")
        self.matches = []
        self.index = 0

    def show(self, event=None):
        self.bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=4)
        self.field.focus_set()
        self.field.selection_range(0, "end")
        return "break"

    def refresh(self, jump=False):
        word = self.query.get()
        self.log.tag_remove("result", "1.0", "end")
        self.matches.clear()
        if word:
            pos = "1.0"
            length = tk.IntVar(master=self.bar)
            while True:
                start = self.log.search(word, pos, stopindex="end-1c", nocase=True, count=length)
                if not start or length.get() < 1:
                    break
                pos = self.log.index(f"{start}+{length.get()}c")
                self.matches.append((start, pos))
                self.log.tag_add("result", start, pos)
        if jump:
            self.index = 0
        self.select(0, jump)

    def select(self, step, jump=True):
        self.log.tag_remove("chosen", "1.0", "end")
        if self.matches:
            self.index = (self.index + step) % len(self.matches)
            start, stop = self.matches[self.index]
            self.log.tag_add("chosen", start, stop)
            self.count.configure(text=f"{self.index+1} / {len(self.matches)}")
            if jump:
                self.log.see(start)
        else:
            self.count.configure(text="0件" if self.query.get() else "履歴を検索")
        return "break"

    def next(self, event=None):
        return self.select(1)

    def previous(self, event=None):
        return self.select(-1)

    def close(self, event=None):
        self.query.set("")
        self.bar.grid_remove()
        self.p.entry.focus_set()
        return "break"


class Captions:
    """An independent projector window. Never mirror the operator's log."""

    def __init__(self, panel):
        self.panel = panel
        self.window = None
        self.line = ""
        self.game_text = ""
        self.result_timer = None
        self.sensors = False
        self.pending_sample = None
        self.readout = ""
        self.show_timer = False
        self.timer_text = ""
        self.timer_notice = None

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
        win.bind("<F10>", self.toggle_sensors)
        win.bind("<Control-k>", self.toggle_timer)
        tk.Label(win, text="サンタもん   /   SPARK GARAGE", bg="#10473e", fg="#ffd485",
                 font=self.panel.face(14, True)).pack(pady=14)
        self.body = tk.Label(win, text=self.visible_text(), justify="center", bg="#10473e", fg="white")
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

    def visible_text(self):
        if self.game_text:
            return self.game_text
        if self.show_timer and self.timer_text:
            return self.timer_text
        return self.readout if self.sensors else self.line

    def toggle_timer(self, event=None):
        self.show_timer = not self.show_timer
        if self.show_timer:
            self.end_sensors()
        if self.window is None:
            return self.toggle()
        self.render(self.visible_text())
        return "break"

    def timer(self, text, finished=False):
        if self.timer_notice is not None:
            self.panel.root.after_cancel(self.timer_notice)
            self.timer_notice = None
        self.timer_text = text
        if finished and self.show_timer:
            self.timer_text = "時間になりました！"
            self.timer_notice = self.panel.root.after(3000, self.timer, "")
        if self.show_timer and not self.game_text:
            self.render(self.visible_text())

    def sensor_sample(self, data):
        if not self.sensors:
            return
        if not data:
            self.readout = "micro:bit 未接続"
            self.flush_sample()
            return

        def value(key, unit):
            v = data.get(key)
            return f"{v}{unit}" if isinstance(v, (int, float)) else "—"

        line = (f"明るさ  {value('light', ' / 255')}\n傾き  {value('tilt', '°')}\n"
                f"本体温度  {value('temp', ' ℃')}\n磁場  {value('mag', ' µT')}")
        if line != self.readout:
            self.readout = line
            if self.pending_sample is None and not self.game_text:
                self.pending_sample = self.panel.root.after(150, self.flush_sample)

    def flush_sample(self):
        if self.pending_sample is not None:
            self.panel.root.after_cancel(self.pending_sample)
            self.pending_sample = None
        if self.sensors and not self.game_text:
            self.render(self.readout)

    def end_sensors(self):
        self.sensors = False
        self.flush_sample()
        self.readout = ""

    def toggle_sensors(self, event=None):
        self.show_timer = False
        if self.sensors:
            self.end_sensors()
        else:
            self.sensors = True
            self.sensor_sample(self.panel.board)
        if self.window is None:
            return self.toggle()
        self.render(self.visible_text())
        return "break"

    def update(self, text):
        self.line = text
        if not self.game_text and not self.sensors:
            self.render(self.visible_text())

    def game(self, text, result=False):
        if self.result_timer is not None:
            self.panel.root.after_cancel(self.result_timer)
            self.result_timer = None
        self.game_text = text
        self.render(self.visible_text())
        if result:
            self.result_timer = self.panel.root.after(2400, self.game, "")

    def render(self, text):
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
            self.end_sensors()
            self.show_timer = False
            self.window.destroy()
            self.window = None
        return "break"
