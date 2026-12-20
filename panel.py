"""Tk frontend for the two queues shared with the local conversation worker."""

from collections import deque
from pathlib import Path
from queue import Empty
import tkinter as tk
from tkinter import filedialog, font
from time import monotonic

from melody_view import MelodyView
from play_help import PlayHelp
from showcase import Captions, HistorySearch


PINE, GREEN, MINT = "#10473e", "#176555", "#d9ede3"
INK, DIM, SNOW = "#193c36", "#536b64", "#f6f7f1"
RED, GOLD, WHITE = "#ae3940", "#ffd485", "#ffffff"
TEXT_LIMIT = 220
ENTRY_HINT = "文字で話しかける　Ctrl＋↑↓ で送信履歴"


class _Panel:
    def __init__(self, root, events, commands):
        self.root, self.events, self.commands = root, events, commands
        self.board = {}
        self.recognition = None  # F8 can buffer one request while loading.
        self.manual_only = False
        self.capturing = False
        root.bind("<Control-l>", lambda _: self.commands.put(("toggle_manual", None)))
        self.message_lines = deque()
        self.sent_texts = deque(maxlen=20)
        self.recall_index = None
        self.saved_draft = ""
        self.clear_requests = 0
        self.speaker = "board"
        self.closed = False
        dpi_scale = root.winfo_fpixels("1i") / 96
        available_w = root.winfo_screenwidth() - round(32 * dpi_scale)
        available_h = root.winfo_screenheight() - round(96 * dpi_scale)
        # Keep the controls and a few lines of conversation on short, high-DPI displays.
        self.scale = min(dpi_scale, available_w / 584, available_h / 440)
        p = self.px
        names = set(font.families(root))
        self.font = next((f for f in ("Yu Gothic UI", "Noto Sans JP", "Meiryo UI")
                          if f in names), "TkDefaultFont")
        root.title("サンタもんのおしゃべり")
        root.configure(bg=SNOW)
        w = min(p(718), available_w)
        h = min(p(698), available_h)
        compact = h < p(518)
        root.geometry(f"{w}x{h}")
        root.minsize(min(w, p(584)), min(h, p(518)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)

        top = tk.Frame(root, bg=PINE, padx=p(18), pady=p(4 if compact else 12))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        self.tree(top).grid(row=0, column=0, rowspan=2, padx=(0, p(15)))
        self.label(top, "クリスマスの妖精 サンタもん  ｜  スパークガレージ", 10, GOLD, True).grid(
            row=0, column=1, sticky="sw")
        self.connection = self.label(top, "micro:bit を探しています", 10, MINT)
        self.connection.grid(row=0, column=2, sticky="se")
        self.status = self.label(top, "準備中", 18, WHITE, True)
        self.status.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.detail = self.label(top, "声の準備ができるまで、少し待ってね。", 10, MINT)
        self.detail.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(p(6), 0))
        top.bind("<Configure>", self.wrap_header)

        controls = tk.Frame(root, bg=WHITE, padx=p(16), pady=p(4 if compact else 10))
        controls.grid(row=1, column=0, sticky="ew")
        controls.columnconfigure(2, weight=1)
        chatter = tk.Frame(controls, bg=WHITE)
        chatter.grid(row=0, column=0, columnspan=7, sticky="ew", pady=(0, p(6)))
        chatter.columnconfigure(2, weight=1)
        self.auto_button = self.button(chatter, "", lambda: self.set_auto(not self.auto, notify=True))
        self.auto_button.grid(row=0, column=0)
        self.set_auto(True)
        self.listen = self.button(chatter, "今は聞いて（8秒） F8", lambda: self.commands.put(("listen", None)),
                                  GOLD, PINE)
        self.listen.grid(row=0, column=1, padx=p(10))
        self.listen_held = False
        self.push_to_talk = False
        root.bind("<Control-KeyPress-F8>", self.hold_press)
        root.bind("<F7>", lambda _: self.commands.put(("replay_reply", None)))
        root.bind("<F6>", lambda _: self.commands.put(("sensitivity", None)))
        root.bind("<KeyPress-F8>", self.listen_press)
        root.bind("<KeyRelease-F8>", self.listen_release)
        root.bind("<Escape>", lambda _: self.commands.put(("cancel_listen", None)), add="+")
        root.bind("<FocusOut>", self.focus_lost, add="+")
        self.auto_hint = self.label(chatter, "", 10)
        self.auto_hint.grid(row=0, column=2, sticky="e")
        self.mic = self.button(controls, "マイク  OFF", self.toggle_mic)
        self.mic.grid(row=1, column=0, sticky="w")
        self.label(controls, "入力音量", 9).grid(row=1, column=1, padx=(p(12), 0))
        self.meter = tk.Canvas(controls, height=p(22), width=p(90), bg=WHITE,
                               highlightthickness=0)
        self.meter.grid(row=1, column=2, sticky="ew", padx=p(10))
        self.label(controls, "返事の音声", 10).grid(row=1, column=3, padx=p(9))
        self.outputs = {}
        for i, (key, name) in enumerate((("board", "本体"), ("pc", "PC"), ("captions", "字幕"))):
            button = self.button(controls, name, lambda k=key: self.choose(k))
            button.grid(row=1, column=4+i, padx=(p(2), 0))
            self.outputs[key] = button
        self.choose("board", notify=False)
        self.meter.bind("<Configure>", lambda _: self.draw_meter())

        values = tk.Frame(root, bg=SNOW, padx=p(14), pady=p(3 if compact else 10))
        values.grid(row=2, column=0, sticky="ew")
        self.values = {}
        columns = (("mood", "ごきげん"), ("shakes", "振った回数"),
                   ("temp", "本体温度"), ("light", "明るさ"), ("mag", "磁場"))
        for col, (key, caption) in enumerate(columns):
            values.columnconfigure(col, weight=1, uniform="columns")
            self.label(values, caption, 9, DIM).grid(row=0, column=col)
            value = self.label(values, "—", 11, INK, True)
            value.grid(row=1, column=col)
            self.values[key] = value

        history = tk.Frame(root, bg=WHITE, highlightbackground="#d6e2db",
                           highlightthickness=1)
        history.grid(row=3, column=0, sticky="nsew", padx=p(16))
        history.rowconfigure(1, weight=1)
        history.columnconfigure(0, weight=1)
        line = tk.Frame(history, bg=WHITE)
        line.grid(row=0, column=0, columnspan=2, sticky="ew", padx=p(12),
                  pady=p(2 if compact else 6))
        self.guide = PlayHelp(self)
        self.captions = Captions(self)
        root.bind("<F2>", self.captions.toggle)
        root.bind("<F10>", self.captions.toggle_sensors)
        root.bind("<F1>", self.guide.show)
        root.bind("<F3>", self.guide.next_example)
        root.bind("<Control-F3>", self.guide.previous_example)
        root.bind("<Shift-F3>", lambda _: self.commands.put(("retry_game", None)))
        root.bind("<F4>", lambda _: self.commands.put(("toggle_review", None)))
        root.bind("<F5>", lambda _: self.commands.put(("auto_reason", None)))
        root.bind("<F9>", lambda _: self.commands.put(("reload_hearing", None)))
        root.bind("<Control-t>", lambda _: self.commands.put(("timing", None)))
        root.bind("<Control-g>", lambda _: self.commands.put(("game_record", None)))
        root.bind("<Control-d>", lambda _: self.commands.put(("voice_counts", None)))
        root.bind("<Control-b>", lambda _: self.commands.put(("rehearsal", None)))
        root.bind("<Control-j>", lambda _: self.commands.put(("toggle_name", None)))
        self.last_transcript = ""
        self.last_performance = None
        root.bind("<Control-r>", self.edit_transcript)
        self.button(line, "遊び方  F1", self.guide.show).pack(side="left")
        self.button(line, "会話をクリア", self.clear, WHITE, DIM).pack(side="right")
        self.button(line, "♪ 歌って", lambda: self.commands.put(("text", "歌って！"))).pack(side="right")
        self.melody = MelodyView(self)
        self.mimic = self.button(line, "鼻歌をまねる", self.melody.show, GOLD)
        self.mimic.pack(side="right", padx=p(6))
        self.clip = self.label(line, "", 10, GREEN)
        self.timer = self.label(line, "", 11, RED, True)
        self.timer.pack(side="left", padx=p(4))
        self.clip.pack(side="left", padx=p(10))
        self.log = tk.Text(history, bg=WHITE, fg=INK, font=self.face(12),
                           width=1, height=1, relief="flat", padx=p(15), pady=p(3),
                           cursor="arrow", wrap="char", state="disabled", spacing2=p(2),
                           selectbackground=MINT, selectforeground=INK)
        scroll = tk.Scrollbar(history, command=self.log.yview, width=p(13))
        self.unread = 0
        self.latest = self.button(self.log, "", self.jump_latest, GOLD)
        self.log.configure(yscrollcommand=lambda first, last: self.on_scroll(scroll, first, last))
        self.log.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        self.log.tag_configure("user", justify="right", lmargin1=p(38), lmargin2=p(38))
        self.log.tag_configure("santa", rmargin=p(38))
        self.log.tag_configure("user_name", foreground=RED, font=self.face(10, True))
        self.log.tag_configure("santa_name", foreground=GREEN, font=self.face(10, True))
        self.log.tag_configure("info", foreground=DIM, font=self.face(10))
        self.log.tag_configure("message", spacing3=p(12))
        self.search = HistorySearch(self)
        root.bind("<Control-f>", self.search.show)
        self.hint = self.label(self.log, "「サンタもん、なんか歌って！」と話しかけてみよう", 11, DIM)
        self.hint.place(relx=0.5, rely=0.45, anchor="center")

        form = tk.Frame(root, bg=SNOW, padx=p(16), pady=p(4 if compact else 10))
        form.grid(row=4, column=0, sticky="ew")
        form.columnconfigure(0, weight=1)
        self.entry_label = self.label(form, ENTRY_HINT, 10, DIM)
        self.entry_label.grid(row=0, column=0, sticky="w")
        border = tk.Frame(form, bg=WHITE, padx=p(10), pady=p(7),
                          highlightbackground="#c4d6cc", highlightthickness=1)
        border.grid(row=1, column=0, sticky="ew", pady=(p(4), 0))
        self.draft = tk.StringVar(master=root)
        self.draft.trace_add("write", self.check_length)
        self.entry = tk.Entry(border, textvariable=self.draft, font=self.face(12), fg=INK, bg=WHITE,
                              relief="flat", insertbackground=GREEN)
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", self.send)
        self.entry.bind("<KP_Enter>", self.send)
        root.bind("<Control-k>", self.captions.toggle_timer)
        self.entry.bind("<Control-k>", self.captions.toggle_timer)
        self.entry.bind("<Control-h>", self.listening_help)
        root.bind("<Control-h>", self.listening_help)
        root.bind("<Control-o>", self.open_recording)
        self.entry.bind("<Control-o>", self.open_recording)
        root.bind("<Control-s>", self.save_performance)
        self.entry.bind("<Control-s>", self.save_performance)
        self.entry.bind("<Control-Up>", lambda _: self.recall(-1))
        self.entry.bind("<Control-Down>", lambda _: self.recall(1))
        self.last_key = 0
        self.entry.bind("<KeyPress>", self.typing)
        self.entry.bind("<FocusIn>", lambda _: border.configure(highlightbackground=GREEN))
        self.entry.bind("<FocusOut>", lambda _: border.configure(highlightbackground="#c4d6cc"))
        self.button(form, "送信", self.send, RED, WHITE).grid(
            row=1, column=1, sticky="ns", padx=(p(8), 0), pady=(p(4), 0))
        self.drop_pending = tk.Button(form, command=lambda: self.commands.put(("drop_pending", None)),
                                      font=self.face(10, True), relief="flat", bg=MINT, fg=PINE,
                                      pady=0, cursor="hand2")
        self.drop_pending.grid(row=0, column=0, sticky="e", padx=p(5))
        self.drop_pending.grid_remove()
        self.label(form, "VOICEVOX:ずんだもん", 9, DIM).grid(row=0, column=1, sticky="e")
        self.entry.focus_set()
        self.update_board({})
        self.poll()

    def px(self, value):
        return round(value * self.scale)

    def face(self, size, bold=False):
        # Negative sizes use pixels, so text follows the same scale as the controls.
        return self.font, -self.px(size * 96 / 72), "bold" if bold else "normal"

    def label(self, parent, text, size, fg=DIM, bold=False):
        return tk.Label(parent, text=text, font=self.face(size, bold), bg=parent["bg"],
                        fg=fg, bd=0, padx=0, pady=0, anchor="w", justify="left")

    def button(self, parent, text, command, bg=MINT, fg=PINE):
        return tk.Button(parent, text=text, command=command, font=self.face(10, True),
                         fg=fg, bg=bg, bd=0, relief="flat", cursor="hand2",
                         activebackground=GOLD, activeforeground=PINE,
                         padx=self.px(14), pady=self.px(6))

    def tree(self, parent):
        # A 5 x 5 matrix in the same motif as the physical display.
        p = self.px
        image = tk.Canvas(parent, width=p(56), height=p(56), bg=PINE, highlightthickness=0)
        for y, line in enumerate(("..*..", ".ooo.", "..o..", "ooooo", "..*..")):
            for x, c in enumerate(line):
                a, b = 2 + x * 11, 2 + y * 11
                color = {"*": GOLD, "o": "#9de4bf", ".": "#286356"}[c]
                image.create_oval(p(a), p(b), p(a+8), p(b+8), fill=color, outline="")
        return image

    def wrap_header(self, event):
        self.detail.configure(wraplength=max(1, event.width - self.px(42)))
        self.status.configure(wraplength=max(1, event.width - self.px(112)))

    def choose(self, key, notify=True):
        self.speaker = key
        for k, button in self.outputs.items():
            button.configure(bg=GREEN if k == key else MINT, fg=WHITE if k == key else PINE)
        if notify:
            self.commands.put(("speaker", key))

    def set_auto(self, enabled, notify=False):
        self.auto = enabled
        self.auto_button.configure(text="自動おしゃべり  ON" if enabled else "自動おしゃべり  OFF",
                                   bg=GREEN if enabled else MINT, fg=WHITE if enabled else PINE)
        if notify:
            self.commands.put(("auto", enabled))

    def toggle_mic(self):
        if self.board:
            self.commands.put(("mic", not self.board["mic"]))

    def listen_press(self, event):
        # Holding F8 on Windows sends repeated key-down events.
        if not self.listen_held:
            self.listen_held = True
            self.listen.invoke()  # Tk ignores invocations of a disabled button.
        return "break"

    def hold_press(self, event):
        if not self.listen_held and self.listen["state"] == "normal":
            self.listen_held = self.push_to_talk = True
            self.commands.put(("hold", "begin"))
        return "break"

    def focus_lost(self, event):
        if self.push_to_talk:
            self.commands.put(("hold", "cancel"))
        self.push_to_talk = self.listen_held = False

    def listen_release(self, event):
        if self.push_to_talk:
            self.commands.put(("hold", "send"))
            self.push_to_talk = False
        self.listen_held = False

    def typing(self, event):
        # Japanese IME composition can leave the entry temporarily empty.
        self.last_key = monotonic()
        if event and (event.char or event.keysym in ("BackSpace", "Delete", "Kanji", "Process")):
            self.commands.put(("typing", self.last_key))

    def can_show_melody(self):
        if self.guide.win is not None:
            return False
        focus = self.root.focus_get()
        return (self.root.winfo_viewable() and focus is not None and
                not (focus == self.entry and (self.entry.get() or monotonic() - self.last_key < 2)))

    def check_length(self, *_):
        size = len(self.draft.get().strip())
        if size > TEXT_LIMIT:
            self.entry_label.configure(text=f"{TEXT_LIMIT}文字以内にしてね（現在{size}文字）", fg=RED)
        else:
            self.entry_label.configure(text=ENTRY_HINT, fg=DIM)

    def open_recording(self, event=None):
        if self.draft.get():
            self.entry_label.configure(text="下書きを送るか消してからCtrl＋Oで開いてね。")
            return "break"
        path = filedialog.askopenfilename(parent=self.root, title="10秒以内の声を下書きにする",
                                          filetypes=[("音声ファイル", "*.wav")])
        if path:
            self.commands.put(("voice_file", path))
        return "break"

    def save_performance(self, event=None):
        wav = self.last_performance
        if not wav:
            self.entry_label.configure(text="ベルや光のドラムを演奏してから保存してね。")
            return "break"
        path = filedialog.asksaveasfilename(parent=self.root, title="作った演奏を新しいWAVに保存",
                                           defaultextension=".wav", filetypes=[("WAV", "*.wav")],
                                           confirmoverwrite=False)
        if not path or self.last_performance is not wav:
            return "break"
        target = Path(path)
        if target.suffix.lower() != ".wav":
            self.entry_label.configure(text="拡張子は .wav にしてね。")
            return "break"
        try:
            with target.open("xb") as stream:
                stream.write(wav)
        except FileExistsError:
            self.entry_label.configure(text="同じ名前のファイルがあります。別の名前で保存してね。")
        except OSError:
            self.entry_label.configure(text="保存できませんでした。空き容量や保存先を確認してね。")
        else:
            self.message("info", "演奏をWAVに保存したのだ！")
        return "break"

    def listening_help(self, event=None):
        # Stop Tk's Control-H (backspace) binding from changing a draft.
        self.commands.put(("listening_report", None))
        return "break"

    def edit_transcript(self, event=None):
        if not self.last_transcript:
            self.entry_label.configure(text="音声で受け取った質問はまだありません。")
        elif self.draft.get():
            self.entry_label.configure(text="下書きを送るか消してからCtrl＋Rで取り出せます。")
        else:
            self.recall_index = None
            self.saved_draft = ""
            self.draft.set(self.last_transcript)
            self.entry.icursor("end")
            self.entry.xview_moveto(1.0)
        self.entry.focus_set()
        return "break"

    def recall(self, step):
        if self.recall_index is None:
            if not self.sent_texts or step > 0:
                return "break"
            self.saved_draft = self.draft.get()
            self.recall_index = len(self.sent_texts)
        self.recall_index = max(0, self.recall_index + step)
        if self.recall_index >= len(self.sent_texts):
            self.draft.set(self.saved_draft)
            self.recall_index = None
            self.saved_draft = ""
        else:
            self.draft.set(self.sent_texts[self.recall_index])
        self.entry.icursor("end")
        self.entry.xview_moveto(1.0)
        return "break"

    def send(self, event=None):
        text = self.entry.get().strip()
        if text and len(text) <= TEXT_LIMIT:
            self.commands.put(("text", text))
            if not self.sent_texts or self.sent_texts[-1] != text:
                self.sent_texts.append(text)
            self.recall_index = None
            self.saved_draft = ""
            self.entry.delete(0, "end")
        self.entry.focus_set()
        return "break"

    def clear(self):
        self.captions.end_sensors()
        self.captions.timer("")
        self.captions.show_timer = False
        self.last_transcript = ""
        self.last_performance = None
        self.guide.clear_plan()
        self.captions.game("")
        self.captions.update("")
        self.search.close()
        self.reset_unread()
        if self.recall_index is not None and self.draft.get() == self.sent_texts[self.recall_index]:
            self.draft.set(self.saved_draft)
        self.recall_index = None
        self.saved_draft = ""
        self.sent_texts.clear()
        self.message_lines.clear()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.hint.place(relx=0.5, rely=0.45, anchor="center")
        # Keep consuming telemetry while messages before the worker's
        # acknowledgement are being drained. Two clicks need two replies.
        self.clear_requests += 1
        self.commands.put(("clear", None))

    def reset_unread(self):
        self.unread = 0
        self.latest.place_forget()

    def on_scroll(self, scrollbar, first, last):
        scrollbar.set(first, last)
        if self.unread and float(last) >= 1.0:
            self.reset_unread()

    def jump_latest(self):
        self.log.yview_moveto(1.0)
        self.reset_unread()

    def message(self, role, text):
        if role == "santa":
            self.captions.update(str(text).strip())
        # Tk preserves the visible text even when earlier lines expire.
        follow = not self.message_lines or self.log.yview()[1] >= 1.0
        self.hint.place_forget()
        self.log.configure(state="normal")
        text = str(text).strip() + "\n"
        # Count logical lines so a song, including its title and lyrics, expires as one entry.
        self.message_lines.append(text.count("\n") + (role != "info"))
        if len(self.message_lines) > 80:
            self.log.delete("1.0", f"{self.message_lines.popleft() + 1}.0")
        if role != "info":
            name = "あなた" if role == "user" else "サンタもん"
            self.log.insert("end", name + "\n", (role, role + "_name"))
        self.log.insert("end", text, (role, "message"))
        self.log.configure(state="disabled")
        if self.search.query.get():
            self.search.refresh()
        if follow:
            self.jump_latest()
        else:
            self.unread = min(self.unread + 1, len(self.message_lines))
            self.latest.configure(text=f"新着 {self.unread}件 ↓")
            self.latest.place(relx=.5, rely=1, anchor="s", y=-self.px(6))

    def draw_meter(self):
        bar = self.meter
        w, h = bar.winfo_width(), bar.winfo_height()
        if w < 2:
            return
        bar.delete("all")
        active = self.board.get("mic", False)
        level = self.board.get("level", 0) if active else 0
        threshold = max(1, self.board.get("threshold", 0))
        n = 24
        # The fixed marker at 1/3 tracks the board's adaptive speech threshold.
        for i in range(n):
            color = GREEN if i < n // 3 else "#d18b28"
            bar.create_rectangle(round(i*w/n), self.px(4), round((i+1)*w/n)-self.px(2),
                                 h-self.px(4), outline="",
                                 fill=color if level*n > 3*threshold*i else "#dce7e1")
        if active:
            bar.create_line(w/3, 0, w/3, h, width=self.px(2), fill=PINE)

    def update_board(self, data):
        if (not data or not self.board or data["mic"] != self.board["mic"] or
                self.recognition != getattr(self, "_last_recognition", None)):
            self._last_recognition = self.recognition
            if self.recognition is False:
                hint = "音声認識を開始できません\n文字で話しかけてね"
            elif not data:
                hint = "自動おしゃべりは本体から流れます"
            elif data["mic"]:
                hint = "自動おしゃべりは本体から流れます\n声で「静かにして」「またしゃべって」"
            else:
                hint = "声で話しかけるには\nマイクをONにしてね"
            self.auto_hint.configure(text=hint)
            self.hint.configure(text="「サンタもん、なんか歌って！」と話しかけてみよう"
                                if data.get("mic") and self.recognition is not False
                                else "下の入力欄に「歌って！」と入れてみよう")
        self.board = data
        self.captions.sensor_sample(data)
        self.mimic.configure(state="normal" if data.get("mimic") else "disabled",
                             bg=GOLD if data.get("mimic") else SNOW)
        self.melody.update_board(data)
        active = data.get("mic", False)
        self.listen.configure(state="normal" if active and self.recognition is not False else "disabled")
        self.mic.configure(text="マイク  ON" if active else "マイク  OFF",
                           state="normal" if data else "disabled",
                           bg=GREEN if active else MINT, fg=WHITE if active else PINE)
        self.connection.configure(text=f"●  micro:bit  {data['port']}" if data else "micro:bit 未接続")
        clip = data.get("clip", "")
        self.clip.configure(text=clip.strip() if clip else "")
        units = {"mood": "", "shakes": " 回", "temp": " ℃", "light": " / 255", "mag": " µT"}
        for key, label in self.values.items():
            value = data.get(key)
            label.configure(text="—" if value is None else f"{value}{units[key]}")
        self.draw_meter()

    def poll(self):
        board = None
        for _ in range(128):
            try:
                key, value = self.events.get_nowait()
            except Empty:
                break
            if key == "board":
                board = value
            elif key == "recognition":
                self.recognition = value
                if board is None:
                    board = self.board
            elif key == "offline":
                board = {}
            elif key == "auto":
                self.set_auto(value)
            elif key == "speaker":
                self.choose(value, notify=False)
            elif key == "timer":
                self.timer.configure(text=value)
                if not self.clear_requests:
                    self.captions.timer(value)
            elif key == "timer_finished" and not self.clear_requests:
                self.captions.timer("", finished=True)
            elif key == "pending":
                if value:
                    self.drop_pending.configure(text=f"{value}件待ち・最後を取り消す")
                    self.drop_pending.grid()
                else:
                    self.drop_pending.grid_remove()
            elif key in ("capture", "manual"):
                if key == "capture":
                    self.capturing = value
                else:
                    self.manual_only = value
                label = "手動のみ（8秒） F8" if self.manual_only else "今は聞いて（8秒） F8"
                self.listen.configure(text="話し終わった F8" if self.capturing else label,
                                      fg=WHITE if self.capturing else PINE, bg=RED if self.capturing else GOLD)
            elif key == "cleared":
                self.clear_requests = max(0, self.clear_requests - 1)
            elif key == "performance_wav":
                if not self.clear_requests:
                    self.last_performance = value
            elif key == "transcript":
                if not self.clear_requests:
                    self.last_transcript = value
            elif key == "review":
                if not self.clear_requests:
                    if self.draft.get():
                        self.message("info", "新しい音声入力があります。下書きを送るか消してCtrl＋Rで確認してね。")
                    else:
                        self.edit_transcript()
                        self.message("info", "音声入力を確認してEnterで送信してね。")
            elif key == "game":
                if not self.clear_requests:
                    self.captions.game(*value)
            elif key in ("user", "santa", "info"):
                if not self.clear_requests:
                    self.message(key, value)
            elif key == "status":
                self.status.configure(text=value)
            elif key == "detail":
                self.detail.configure(text=value)
        if board is not None:
            self.update_board(board)
        if not self.closed:
            self.root.after(50, self.poll)

    def close(self):
        if not self.closed:
            self.closed = True
            self.commands.put(("stop", None))
            self.root.destroy()


def run_panel(events, commands):
    root = tk.Tk()
    _Panel(root, events, commands)
    root.mainloop()
