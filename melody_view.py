"""Display the score and playhead reported by the micro:bit, without recording audio."""

from math import log2
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

import score_project
from score_analysis import REPORTS
from score import FPS, NAMES, accompaniment, csv_file, midi_file, midi_parts, name, phrase, subtitle_file
from score_controls import ArrangementMenu
from score_editor import (Editor, EditMenu, earlier, later, lengthen, lower_note,
                          make_rest, raise_note, shorten)
from score_player import Preview
from score_practice import Practice, comparison, drill, duet, matched_reference, overlay, pitch_miss, practice_csv
from score_practice import single_pitch, steady_pitch
from score_wav import metronome_wav
from score_wav import guide_wav
from score_wav import bell_wav
from score_wav import ladder_wav
from score_wav import backing_wav, counted_wav, rehearsal_wav, render_wav


PINE, GREEN, MINT = "#10473e", "#18705c", "#abe9cd"
SNOW, GOLD, WHITE, RED = "#f6f7f1", "#ffd485", "#ffffff", "#ae3940"
SECONDS = 5


def sung_key(midi, shift):
    # Same register as sing_hz in melody.h, including clipping very wide phrases.
    return min(75, max(59, midi + shift))


def pitch(tune):
    """Return the measured pitch while listening, or the transposed note being played."""
    hz = tune.get("hz", 0)
    if tune.get("phase") == 1 and hz > 0:
        return round(69 + 12 * log2(hz / 440)), hz
    if tune.get("phase") == 2:
        for start, duration, midi in tune["notes"]:
            if start <= tune["frame"] < start + duration:
                key = sung_key(midi, tune["shift"])
                return key, round(440 * 2 ** ((key - 69) / 12))
    return None, 0


class MelodyView:
    def __init__(self, panel):
        self.panel = panel
        self.window = None
        self.phase = 0
        self.notes = ()
        self.failed = False
        self.center = None
        self.selected = self.end_note = None
        self.editor = Editor()
        self.loaded = False
        self.previous_score = None
        self.previewing_reference = self.comparing = False
        self.player = Preview(panel.root, self.preview_changed, self.preview_error)

    def update_board(self, data):
        tune = data.get("tune") or {}
        phase = tune.get("phase", 0)
        started = phase == 1 and self.phase != 1
        if not data.get("mimic"):
            self.previous_score = None
        elif started and self.window is not None and self.editor.notes:
            # Take the copy before the board replaces the old score with a fresh recording.
            self.previous_score = self.editor.notes, self.arrange.settings()
        self.phase = phase
        if started or not data.get("mimic"):
            self.center = None
            self.notes = ()
            self.failed = False
        if phase in (1, 2):
            self.notes = tune["notes"]
            self.failed = False
        elif phase == 3:
            self.failed = True
            self.notes = ()
        if started or phase == 3 or not data.get("mimic"):
            self.editor.reset()
            self.loaded = False
        if not self.loaded and self.editable() and self.editor.original != tuple(self.notes):
            self.editor.reset(self.notes)
        if not self.editable():
            self.selected = self.end_note = None
            # A saved reference can still play after an unsuccessful attempt.
            if phase or not data.get("mimic") or not self.previewing_reference:
                self.player.stop()
        if started and self.window is None and self.panel.can_show_melody():
            self.show()
        elif self.window is not None:
            changed = self.buttons()
            if changed or phase in (1, 2):
                self.draw()

    def show(self):
        if self.window is not None:
            self.window.deiconify()
            self.window.lift()
            return
        panel = self.panel
        p = panel.px
        win = self.window = tk.Toplevel(panel.root, bg=SNOW)
        win.title("サンタもんの鼻歌まねっこ")
        self.menubar = tk.Menu(win)
        self.files = tk.Menu(self.menubar, tearoff=False)
        self.files.add_command(label="作業用の譜面を開く…", command=self.open_project)
        self.files.add_command(label="譜面全体と設定を保存…", command=self.save_project)
        self.files.add_command(label="声部別のMIDIを保存…", command=lambda: self.save_score("MIDI（声部別）"))
        self.files.add_command(label="演奏データをCSVで保存…", command=lambda: self.save_score("CSV"))
        self.files.add_command(label="練習用WAVを保存（左に主旋律・右に輪唱と伴奏）…",
                               command=lambda: self.save_score("練習用WAV"))
        self.files.add_command(label="主旋律の音名をSRT字幕で保存…", command=lambda: self.save_score("SRT字幕"))
        self.files.add_command(label="カラオケWAVを保存（主旋律なし）…", command=lambda: self.save_score("カラオケWAV"))
        self.files.add_command(label="カウント付きWAVを保存…", command=lambda: self.save_score("カウント付きWAV"))
        self.files.add_command(label="メトロノーム付きWAVを保存…", command=lambda: self.save_score("メトロノーム付きWAV"))
        self.files.add_command(label="歌い出しガイド付きカラオケWAVを保存…", command=lambda: self.save_score("歌い出しガイド付きカラオケWAV"))
        self.files.add_command(label="クリスマスベルWAVを保存…", command=lambda: self.save_score("クリスマスベルWAV"))
        self.files.add_command(label="段階練習WAV（80%・90%・本番）を保存…", command=lambda: self.save_score("段階練習WAV（80%・90%・本番）"))
        self.files.add_command(label="原譜CSVを開く…", command=lambda: self.open_project(csv_mode=True))
        self.files.add_command(label="前の聞き取り開始直前の譜面に戻す", command=self.restore_previous,
                               state="disabled")
        self.menubar.add_cascade(label="ファイル", menu=self.files)
        self.transport = tk.Menu(self.menubar, tearoff=False)
        self.transport.add_command(label="一時停止", accelerator="P", command=self.player.toggle_pause,
                                   state="disabled")
        self.menubar.add_cascade(label="試聴", menu=self.transport)
        self.training = tk.Menu(self.menubar, tearoff=False)
        self.guide = tk.BooleanVar(win, False)
        self.training.add_checkbutton(label="お手本の輪郭を重ねる", variable=self.guide, command=self.draw)
        self.training.add_command(label="PCの譜面全体をお手本に", command=self.use_pc_reference,
                                  state="disabled")
        self.training.add_command(label="お手本と今回を聴き比べる", command=self.toggle_comparison,
                                  state="disabled")
        self.training.add_command(label="今回のキーと速さで聴き比べる",
                                  command=lambda: self.toggle_comparison("matched"), state="disabled")
        self.training.add_command(label="音程のずれた所を反復", command=lambda: self.toggle_comparison("drill"),
                                  state="disabled")
        self.training.add_command(label="ベストの鼻歌を聴く",
                                  command=lambda: self.toggle_reference_preview("best"), state="disabled")
        self.training.add_command(label="リズムのずれた所を反復",
                                  command=lambda: self.toggle_comparison("rhythm"), state="disabled")
        self.training.add_command(label="お手本と今回を重ねて聴く",
                                  command=lambda: self.toggle_comparison("duet"), state="disabled")
        self.training.add_command(label="音程ベストを譜面で保存…", command=self.save_best, state="disabled")
        self.training.add_command(label="ベストと今回を聴き比べる",
                                  command=lambda: self.toggle_comparison("best"), state="disabled")
        self.training.add_command(label="音程とタイミングのずれをCSVで保存…",
                                  command=self.save_practice, state="disabled")
        self.training.add_command(label="リズムだけを聴き比べる",
                                  command=lambda: self.toggle_comparison("single"), state="disabled")
        self.training.add_command(label="高さだけを聴き比べる",
                                  command=lambda: self.toggle_comparison("steady"), state="disabled")
        self.training.add_command(label="音の長さが違う所を反復",
                                  command=lambda: self.toggle_comparison("duration"), state="disabled")
        self.training.add_command(label="比較WAVを保存（左にお手本・右に今回）…",
                                  command=self.save_duet, state="disabled")
        self.menubar.add_cascade(label="練習", menu=self.training)
        self.analysis = tk.Menu(self.menubar, tearoff=False)
        for title, report in REPORTS:
            self.analysis.add_command(label=title, command=lambda t=title, r=report: self.analyze(t, r))
        self.menubar.add_cascade(label="分析", menu=self.analysis)
        win.configure(menu=self.menubar)
        w = min(p(960), win.winfo_screenwidth() - p(32))
        h = min(p(620), win.winfo_screenheight() - p(96))
        win.geometry(f"{w}x{h}")
        win.minsize(min(w, p(580)), min(h, p(395)))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<F11>", self.fullscreen)
        win.bind("<Escape>", self.escape)
        win.bind("<Destroy>", self.destroyed)
        for key in ("Left", "Right", "Home", "End"):
            win.bind(f"<{key}>", self.navigate)
        win.bind("<Control-a>", self.clear_selection)
        footer = tk.Frame(win, bg=SNOW, padx=p(18), pady=p(14))
        footer.pack(side="bottom", fill="x")
        self.full = panel.button(footer, "全画面  F11", self.fullscreen, WHITE)
        self.full.pack(side="right")
        self.start = panel.button(footer, "", self.begin, GREEN, WHITE)
        self.stop = panel.button(footer, "停止", self.stop_playback, RED, WHITE)
        self.replay = panel.button(footer, "もう一度再生", self.reprise)
        for button in (self.start, self.stop, self.replay):
            button.pack(side="left", padx=(0, p(9)))
        self.held_keys = set()
        for key in ("space", "r", "R", "t", "T", "p", "P"):
            win.bind(f"<KeyPress-{key}>", self.shortcut)
            win.bind(f"<KeyRelease-{key}>", self.release)
        # Stop Tk's button class from also invoking whichever button has focus.
        for button in (self.start, self.stop, self.replay, self.full):
            button.bind("<KeyPress-space>", self.shortcut)
        win.bind("<FocusOut>", lambda event: self.held_keys.clear())
        self.practice = Practice(win, panel, self.shortcut, self.toggle_reference_preview,
                                 self.player.stop, self.draw)
        self.practice.pack(side="bottom", fill="x", pady=(p(8), 0))
        self.tools = tk.Frame(win, bg=SNOW, padx=p(18))
        self.tools.pack(side="bottom", fill="x")
        self.preview = panel.button(self.tools, "PC 試聴", self.toggle_preview)
        self.save = panel.button(self.tools, "MIDI 保存", self.save_score)
        self.wav_save = panel.button(self.tools, "WAV 保存", lambda: self.save_score("WAV"))
        for button in (self.preview, self.save, self.wav_save):
            button.pack(side="left", padx=(0, p(9)))
            button.bind("<KeyPress-space>", self.shortcut)
        self.edit_menu = EditMenu(self.tools, panel, self.edit, self.restore)
        self.edit_menu.pack(side="left", padx=(0, p(9)))
        self.edit_menu.bind("<KeyPress-space>", self.shortcut)
        win.bind("<Control-Left>", lambda event: self.edit(earlier))
        win.bind("<Control-Right>", lambda event: self.edit(later))
        win.bind("<Control-Up>", lambda event: self.edit(lengthen))
        win.bind("<Control-Down>", lambda event: self.edit(shorten))
        win.bind("<Up>", lambda event: self.edit(raise_note))
        win.bind("<Down>", lambda event: self.edit(lower_note))
        win.bind("<Delete>", lambda event: self.edit(make_rest))
        win.bind("<Control-z>", lambda event: self.restore(False))
        win.bind("<Control-y>", lambda event: self.restore(True))
        self.arrange = ArrangementMenu(self.tools, panel, self.arrangement_changed)
        self.arrange.pack(side="left", padx=(0, p(9)))
        self.arrange.bind("<KeyPress-space>", self.shortcut)
        summary = panel.label(self.tools, "", 10, GREEN, True)
        summary.configure(textvariable=self.arrange.summary)
        summary.bind("<Configure>", lambda e: summary.configure(wraplength=max(1, e.width)))
        summary.pack(side="left", fill="x", expand=True)
        self.sheet = tk.Canvas(win, bg=SNOW, highlightthickness=0)
        self.sheet.pack(fill="both", expand=True)
        self.sheet.bind("<Configure>", self.draw)
        self.staff = None
        self.sheet.bind("<Button-1>", self.select_note)
        self.sheet.bind("<Control-Button-1>", self.insert_note)
        self.sheet.bind("<Shift-Button-1>", lambda event: self.select_note(event, extend=True))
        self.controls = None
        self.buttons()

    def editable(self):
        board = self.panel.board
        return bool(self.phase == 0 and board.get("mimic") and
                    (self.loaded or (self.notes and board.get("has_score"))))

    def displayed_notes(self):
        return self.editor.notes if self.editable() else self.notes

    def edit(self, operation, *, all_if_empty=False):
        if self.editable():
            result = self.editor.apply(operation, self.selection(), all_if_empty=all_if_empty)
            if result is not None:
                self.selected, self.end_note = result
                self.arrangement_changed()
        return "break"

    def restore(self, redo):
        if self.editable():
            result = self.editor.restore(redo)
            if result is not None:
                self.selected, self.end_note = result
                self.arrangement_changed()
        return "break"

    def selection(self):
        if self.selected is not None:
            return tuple(sorted((self.selected, self.end_note)))

    def arrangement_changed(self):
        if self.player.playing:
            self.player.stop()
        else:
            self.draw()

    def parts(self):
        melody = self.arrange.apply(phrase(self.displayed_notes(), self.selection()))
        if not self.arrange.chords.get():
            return melody, []
        backing, names = accompaniment(melody, arpeggio=self.arrange.arpeggio.get(),
                                       smooth=self.arrange.smooth.get(), beats=self.arrange.chord_beats.get(),
                                       waltz=self.arrange.waltz.get())
        return melody + backing, names

    def arrangement(self):
        return self.parts()[0]

    def heading(self):
        if self.player.paused:
            return "♪　試聴を一時停止中　　P  続きから再開　　　Space  停止"
        if self.previewing_reference == "best":
            return "♪　ベストの鼻歌をPCで再生中　　　Space  停止"
        if self.previewing_reference:
            return "♪　お手本をPCで再生中　　下の譜面は今回の鼻歌です。"
        if self.comparing == "duet":
            return "♪　お手本と今回の鼻歌を重ねて再生中　　　Space  停止"
        if self.comparing:
            active = self.player.active
            first = "ベスト" if self.comparing == "best" else "お手本"
            if not active:
                return f"♪　聴き比べ　{first} → 今回の鼻歌"
            part = first if min(active) < 0 else "今回の鼻歌"
            return f"♪　聴き比べ　{part}を再生中　　　Space  停止"
        if self.editable() and self.arrange.chords.get():
            _, names = self.parts()
            active = self.player.active
            labels = [f"【{chord}】" if -1-i in active else chord for i, chord in enumerate(names)]
            style = self.arrange.style("伴奏コード")
            return f"♪　{style}（{self.arrange.chord_beats.get()}拍ずつ）　" + " ｜ ".join(labels)
        if self.editable():
            return "♪　Ctrl＋クリックで空白に音を追加　　　Space  聞き取り・停止　　　R  再演"
        return "♪   サンタもん   ／   micro:bit　　　Space  聞き取り・停止　　　R  再演"

    def reference_range(self):
        if self.editable():
            first, last = self.selection() or (0, len(self.displayed_notes())-1)
            if first < last:
                return first, last

    def use_pc_reference(self):
        selection = self.reference_range()
        if selection is not None:
            # Slice before arranging. Drop the lead-in, but retain internal rests.
            self.practice.set_reference(phrase(self.displayed_notes(), selection))

    def refresh_training(self):
        scope = "選択区間" if self.selection() else "PCの譜面全体"
        self.training.entryconfigure(1, label=f"{scope}をお手本に",
                                     state="normal" if self.reference_range() else "disabled")
        self.training.entryconfigure(2, label="聴き比べを停止" if self.comparing == "raw" else "お手本と今回を聴き比べる",
                                     state="normal" if self.can_compare() else "disabled")
        available = self.can_compare() and matched_reference(self.practice.reference, self.practice.score)
        label = "聴き比べを停止" if self.comparing == "matched" else "今回のキーと速さで聴き比べる"
        self.training.entryconfigure(3, label=label, state="normal" if available else "disabled")
        miss = self.can_compare() and pitch_miss(self.practice.reference, self.practice.score)
        label = f"{miss[0]+1}音目とその前後を反復" if miss else "音程のずれた所を反復"
        self.training.entryconfigure(4, label="反復を停止" if self.comparing == "drill" else label,
                                     state="normal" if miss else "disabled")
        history = self.practice.history
        label = "ベストの鼻歌を聴く" + (f"（音程 {history.best}%）" if history.best_take else "")
        self.training.entryconfigure(5, label="ベストの試聴を停止" if self.previewing_reference == "best" else label,
                                     state="normal" if self.practice.idle and history.best_take else "disabled")
        rhythm = available and drill(self.practice.reference, self.practice.score, rhythm=True)
        label = "リズム反復を停止" if self.comparing == "rhythm" else "リズムのずれた所を反復"
        self.training.entryconfigure(6, label=label, state="normal" if rhythm else "disabled")
        label = "重ね聴きを停止" if self.comparing == "duet" else "お手本と今回を重ねて聴く"
        self.training.entryconfigure(7, label=label, state="normal" if available else "disabled")
        self.training.entryconfigure(8, state="normal" if self.practice.idle and history.best_take else "disabled")

        label = "ベストとの聴き比べを停止" if self.comparing == "best" else "ベストと今回を聴き比べる"
        self.training.entryconfigure(9, label=label, state="normal" if self.can_compare_best() else "disabled")

        self.training.entryconfigure(10, state="normal" if available else "disabled")
        label = "リズム比較を停止" if self.comparing == "single" else "リズムだけを聴き比べる"
        self.training.entryconfigure(11, label=label, state="normal" if self.can_compare() else "disabled")
        label = "高さ比較を停止" if self.comparing == "steady" else "高さだけを聴き比べる"
        self.training.entryconfigure(12, label=label, state="normal" if self.can_compare() else "disabled")
        lengths = available and drill(self.practice.reference, self.practice.score, duration=True)
        label = "音の長さの反復を停止" if self.comparing == "duration" else "音の長さが違う所を反復"
        self.training.entryconfigure(13, label=label, state="normal" if lengths else "disabled")
        self.training.entryconfigure(14, state="normal" if available else "disabled")

    def can_compare_best(self):
        history = self.practice.history
        return self.can_compare() and bool(history.best_take) and history.best_take != history.latest

    def can_compare(self):
        return (self.practice.idle and bool(self.practice.history.latest)
                and self.practice.history.latest == self.practice.score)

    def toggle_comparison(self, mode="raw"):
        if self.comparing == mode:
            self.player.stop()
        elif self.can_compare():
            reference, score = self.practice.reference, self.practice.score
            if mode == "best":
                if not self.can_compare_best():
                    return
                reference = self.practice.history.best_take
            elif mode == "matched":
                reference = matched_reference(reference, score)
            looping = mode in ("drill", "rhythm", "duration")
            if looping:
                pair = drill(reference, score, rhythm=mode == "rhythm", duration=mode == "duration")
            elif mode == "single":
                pair = single_pitch(reference, score)
            elif mode == "steady":
                pair = steady_pitch(reference, score)
            elif mode == "duet":
                pair = duet(reference, score)
            else:
                pair = comparison(reference, score)
            if not pair:
                return
            self.player.stop()
            self.comparing = mode
            self.player.play(pair, loop=looping)

    def toggle_reference_preview(self, mode="reference"):
        score = self.practice.history.best_take if mode == "best" else self.practice.reference
        if self.previewing_reference == mode:
            self.player.stop()
        elif self.practice.idle and score:
            self.player.stop()
            self.previewing_reference = mode
            self.player.play(score)

    def toggle_preview(self):
        if self.player.playing:
            self.player.stop()
        elif self.editable():
            self.player.play(self.arrangement(), self.arrange.speed.get(),
                             loop=self.arrange.loop.get(), click=self.arrange.click.get(), beats=self.arrange.meter())

    def preview_changed(self):
        if not self.player.playing:
            self.previewing_reference = self.comparing = False
        if self.window is not None:
            self.buttons()
            self.transport.entryconfigure(0, label="続きから再開" if self.player.paused else "一時停止",
                                          state="normal" if self.player.playing else "disabled")
            self.practice.listen.configure(text="お手本停止" if self.previewing_reference == "reference" else "聴く")
            self.preview.configure(text="試聴停止" if self.player.playing else "PC 試聴")
            self.draw()

    def preview_error(self):
        self.previewing_reference = self.comparing = False
        messagebox.showerror("PC 試聴", "WindowsのMIDI音源を利用できません。MIDI・WAV保存は使えます。",
                             parent=self.window)

    def analyze(self, title, report):
        if self.editable():
            lead = sorted((n for n in self.arrangement() if n.channel == 0), key=lambda n: n.start)
            if lead:
                result = report(lead, self.arrange.speed.get())
                messagebox.showinfo(title, result, parent=self.window)

    def save_project(self):
        if not self.editable():
            return
        self.write_project(self.displayed_notes(), self.arrange.settings(), "譜面全体と設定を保存", "サンタもんの譜面")

    def save_duet(self):
        if not self.can_compare():
            return
        pair = duet(self.practice.reference, self.practice.score)
        if not pair:
            return
        # The guide uses channel 1 in live playback. Put it in the left ear here.
        parts = [n._replace(channel=1-n.channel) for n in pair]
        path = filedialog.asksaveasfilename(parent=self.window, title="左にお手本・右に今回の鼻歌を保存",
                                           filetypes=[("WAV", "*.wav")], defaultextension=".wav",
                                           initialfile="サンタもんの聴き比べ.wav")
        if path:
            try:
                score_project.write(path, rehearsal_wav(parts))
            except (OSError, ImportError) as exc:
                messagebox.showerror("比較WAVの保存", str(exc), parent=self.window)

    def save_practice(self):
        if not self.can_compare():
            return
        data = practice_csv(self.practice.reference, self.practice.score)
        if not data:
            return
        path = filedialog.asksaveasfilename(parent=self.window, title="練習のずれを保存",
                                           filetypes=[("CSV", "*.csv")], defaultextension=".csv",
                                           initialfile="サンタもんの練習結果.csv")
        if path:
            try:
                score_project.write(path, data)
            except OSError as exc:
                messagebox.showerror("練習結果の保存", str(exc), parent=self.window)

    def save_best(self):
        best = self.practice.history.best_take
        if self.practice.idle and best:
            ticks = 1000 // FPS
            notes = [(n.start//ticks, (n.end-n.start)//ticks, n.key) for n in best]
            self.write_project(notes, score_project.DEFAULTS, "音程ベストを保存", "サンタもんの音程ベスト")

    def write_project(self, notes, settings, title, filename):
        data = score_project.encode(notes, settings)
        path = filedialog.asksaveasfilename(parent=self.window, title=title,
                                           filetypes=[("作業用の譜面", "*.json")],
                                           defaultextension=".json", initialfile=filename+".json")
        if path:
            try:
                score_project.write(path, data)
            except OSError as exc:
                messagebox.showerror("譜面の保存", str(exc), parent=self.window)

    def open_project(self, *, csv_mode=False):
        if self.phase or not self.panel.board.get("mimic"):
            return
        previous = self.editor.notes
        kind, pattern, reader = (("原譜CSV", "*.csv", score_project.read_csv) if csv_mode else
                                 ("作業用の譜面", "*.json", score_project.read))
        path = filedialog.askopenfilename(parent=self.window, title=kind+"を開く",
                                          filetypes=[(kind, pattern)])
        if not path:
            return
        try:
            notes, settings = reader(Path(path))
        except (ValueError, OSError) as exc:
            messagebox.showerror("譜面を開く", str(exc), parent=self.window)
            return
        if self.editor.modified and not messagebox.askyesno(
                "譜面を開く", "現在のPC編集と履歴を置き換えますか？", parent=self.window):
            return
        # A native file dialog can run Tk callbacks while waiting for a path.
        if self.phase or not self.panel.board.get("mimic") or self.editor.notes is not previous:
            return
        self.load_score(notes, settings)

    def restore_previous(self):
        snapshot = self.previous_score
        if not snapshot or self.phase or not self.panel.board.get("mimic"):
            return
        if self.editor.modified and not messagebox.askyesno(
                "譜面を戻す", "現在のPC編集と履歴を置き換えますか？", parent=self.window):
            return
        if snapshot is self.previous_score and not self.phase:
            self.load_score(*snapshot, restored=True)

    def load_score(self, notes, settings, *, restored=False):
        self.player.stop()
        self.editor.reset(self.notes)
        self.editor.notes = notes
        self.loaded = True
        self.restored = restored
        self.selected = self.end_note = self.center = None
        self.buttons()
        self.arrange.load(settings)

    def save_score(self, kind="MIDI"):
        if not self.editable():
            return
        # Take a snapshot before the modal dialog starts another Tk event loop.
        notes, speed = self.arrangement(), self.arrange.speed.get()
        ext, encode = {"MIDI": (".mid", midi_file), "MIDI（声部別）": (".mid", midi_parts),
                       "WAV": (".wav", render_wav), "CSV": (".csv", csv_file),
                       "メトロノーム付きWAV": (".wav", metronome_wav),
                       "歌い出しガイド付きカラオケWAV": (".wav", guide_wav),
                       "クリスマスベルWAV": (".wav", bell_wav),
                       "段階練習WAV（80%・90%・本番）": (".wav", ladder_wav),
                       "カウント付きWAV": (".wav", counted_wav),
                       "カラオケWAV": (".wav", backing_wav),
                       "練習用WAV": (".wav", rehearsal_wav), "SRT字幕": (".srt", subtitle_file)}[kind]
        if encode in (backing_wav, guide_wav) and not any(n.channel for n in notes):
            messagebox.showinfo(kind, "アレンジでコード伴奏・輪唱・ハモリのどれかを選んでください。", parent=self.window)
            return
        options = {"harmony": True} if self.arrange.harmony.get() and encode in (midi_parts, csv_file) else {}
        if encode in (counted_wav, metronome_wav):
            options["beats"] = self.arrange.meter()
        path = filedialog.asksaveasfilename(parent=self.window, title=f"鼻歌を{kind}で保存",
                                           filetypes=[(kind, "*"+ext)], defaultextension=ext,
                                           initialfile="サンタもんの鼻歌"+ext)
        if path:
            try:
                score_project.write(path, encode(notes, speed, **options))
            except (OSError, ImportError) as exc:
                messagebox.showerror(f"{kind} 保存", f"保存できませんでした。\n{exc}", parent=self.window)

    def insert_note(self, event):
        if not self.editable() or not self.staff:
            return "break"
        left, right, top, bottom, high, row = self.staff
        if left <= event.x < right and top <= event.y < bottom:
            frame = int((event.x-left) * (FPS*SECONDS) / (right-left))
            key = high - int((event.y-top) / row)
            result = self.editor.insert(frame, key, self.selection())
            if result is not None:
                self.selected, self.end_note = result
                self.arrangement_changed()
        return "break"

    def select_note(self, event, extend=False):
        if not self.editable():
            return
        x, y = event.x, event.y
        # The text label can cover an entire short note. Hit-test the line below it.
        items = self.sheet.find_overlapping(x-2, y-2, x+2, y+2)
        index = next((int(tag[5:]) for item in reversed(items)
                      for tag in self.sheet.gettags(item) if tag.startswith("note:")), None)
        self.select(index, extend)

    def select(self, index, extend=False):
        self.player.stop()
        self.end_note = index
        if not extend or self.selected is None or index is None:
            self.selected = index
        self.draw()

    def clear_selection(self, event):
        if self.editable():
            self.select(None)
        return "break"

    def navigate(self, event):
        if not self.editable():
            return "break"
        last = len(self.displayed_notes()) - 1
        key = event.keysym
        if key in ("Home", "End") or self.end_note is None:
            index = 0 if key in ("Home", "Right") else last
        else:
            index = min(last, max(0, self.end_note + (1 if key == "Right" else -1)))
        self.select(index, extend=bool(event.state & 1))  # Shift
        return "break"

    def shortcut(self, event):
        key = event.keysym.lower()
        if key not in self.held_keys:
            self.held_keys.add(key)
            if key == "p":
                self.player.toggle_pause()
            elif key == "t":
                if self.editable():
                    self.arrange.tap()
            elif key == "r":
                self.replay.invoke()
            elif self.player.playing or self.phase in (1, 2):
                self.stop.invoke()
            elif self.panel.board.get("mic"):
                # Only the explicit button may turn on a muted microphone.
                self.start.invoke()
        return "break"

    def release(self, event):
        self.held_keys.discard(event.keysym.lower())
        return "break"

    def close(self):
        self.window.destroy()

    def destroyed(self, event):
        if event.widget is self.window:
            self.window = self.practice = None
            self.player.stop()

    def escape(self, event):
        if self.window.attributes("-fullscreen"):
            self.fullscreen()
        else:
            self.close()

    def fullscreen(self, event=None):
        on = not self.window.attributes("-fullscreen")
        self.window.attributes("-fullscreen", on)
        self.full.configure(text="元に戻す  Esc" if on else "全画面  F11")

    def stop_playback(self):
        if self.player.playing:
            self.player.stop()
        else:
            self.panel.commands.put(("mimic", False))

    def reprise(self):
        self.player.stop()
        self.panel.commands.put(("reprise", True))

    def begin(self):
        self.player.stop()
        # Enabling the microphone is a separate action. Wait for board confirmation.
        self.panel.commands.put(("mimic" if self.panel.board.get("mic") else "mic", True))

    def buttons(self):
        board = self.panel.board
        ready, mic, score = board.get("mimic"), board.get("mic"), board.get("has_score")
        controls = ready, mic, score, self.phase, self.player.playing, self.loaded
        if self.controls == controls:
            return False
        self.controls = controls
        if not self.editable():
            self.arrange.clear_taps()
        for index in range(self.files.index("end")):
            opening = index == 0 or self.files.entrycget(index, "label") == "原譜CSVを開く…"
            enabled = (ready and not self.phase) if opening else self.editable()
            self.files.entryconfigure(index, state="normal" if enabled else "disabled")
        self.menubar.entryconfigure("分析", state="normal" if self.editable() else "disabled")
        can_restore = ready and not self.phase and self.previous_score
        self.files.entryconfigure("end", state="normal" if can_restore else "disabled")
        self.practice.update_score(self.notes if self.editable() else (), self.phase, ready)
        for button in (self.save, self.wav_save, self.preview, self.arrange, self.edit_menu):
            button.configure(state="normal" if self.editable() else "disabled")
        busy = self.phase in (1, 2)
        self.start.configure(text="聞き取り開始" if mic or not ready else "マイクをオン")
        for btn, enabled, color in ((self.start, ready and not busy, GREEN),
                                    (self.stop, ready and (busy or self.player.playing), RED),
                                    (self.replay, ready and score and not busy, "#d9ede3")):
            btn.configure(state="normal" if enabled else "disabled",
                          bg=color if enabled else "#e4ebe7", disabledforeground="#677c75")
        return True

    def caption(self, shift):
        if not self.panel.board.get("mimic"):
            return "接続を待っています", "鼻歌に対応した micro:bit をつないでね。"
        if self.phase == 2:
            key = f"（移調 {shift:+d} 半音）" if shift else ""
            clipped = sum(sung_key(midi, shift) != midi + shift for _, _, midi in self.notes)
            if clipped:
                return "サンタもんの歌声", f"本体で再生中{key}　{clipped} 音を歌える音域の端に調整"
            return "サンタもんの歌声", "本体のスピーカーで歌っているよ。" + key
        if self.phase == 1:
            return "鼻歌を聞いているよ", "最長 5 秒。歌い終わって少し静かにすると、まねするよ。"
        if self.editable():
            if self.selected is not None:
                first, last = self.selection()
                if first != last:
                    notes = self.displayed_notes()
                    start, _, first_key = notes[first]
                    last_start, duration, last_key = notes[last]
                    delta = last_key - first_key
                    interval = f"{delta:+d} 半音" if delta else "同じ高さ"
                    span = (last_start+duration-start) / FPS
                    return (f"{first+1} 〜 {last+1} 音目を選択",
                            f"譜面　{name(first_key)} → {name(last_key)}（{interval}）　{span:.2f} 秒　"
                            "区間を試聴・保存　Ctrl＋A で全体")
                start, duration, key = self.displayed_notes()[self.selected]
                title = f"{self.selected+1} 音目　{name(key)}"
                if self.arrange.key.get():
                    title += f"　→ PC {name(key + self.arrange.key.get())}"
                return (title,
                        f"開始 {start/FPS:.2f} 秒　長さ {duration/FPS:.2f} 秒　Shift＋クリックで範囲選択。Ctrl＋A で全体。")
            keys = [midi for _, _, midi in self.displayed_notes()]
            low, high = min(keys), max(keys)
            extent = name(low) if low == high else f"{name(low)} 〜 {name(high)}"
            mic = "" if self.panel.board.get("mic") else "マイクはオフです。"
            if self.loaded:
                title = "聞き取り前の譜面" if self.restored else "ファイルから開いた譜面"
                return title, f"音域　{extent}　　本体の再演は元の鼻歌です。"
            if self.editor.modified:
                return "PCで編集した鼻歌", f"音域　{extent}　　本体の再演は元の鼻歌です。"
            return "聞き取った鼻歌", f"音域　{extent}　　{mic}クリックか ← → で音符を選択。"
        if not self.panel.board.get("mic"):
            return "マイクはオフだよ", "聞き取りには本体のマイクをオンにしてね。"
        if self.failed:
            return "よく聞こえなかったよ", "本体に近づいて、ひとつずつ長めに歌ってみてね。"
        return "鼻歌をまねるよ", "「聞き取り開始」を押すか、本体の A を 0.6 秒長押しして離してね。"

    def draw(self, event=None):
        canvas = self.sheet
        self.refresh_training()
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if self.editable():
            self.edit_menu.refresh(self.editor, self.selection())
        if w < 100 or h < 100:
            return
        canvas.delete("all")
        scale = min(w / 920, h / 510)
        if event:
            # Use the outer height so a change in footer size cannot feed back.
            size = max(self.panel.px(14), round(17 * min(w/920, self.window.winfo_height()/620)))
            for button in (self.start, self.stop, self.replay, self.full):
                button.configure(font=(self.panel.font, -size, "bold"))

        def label(x, y, text, size, color, anchor="center", bold=False):
            face = self.panel.font, -max(1, round(size * scale)), "bold" if bold else "normal"
            canvas.create_text(x, y, text=text, fill=color, anchor=anchor, font=face)

        notes = self.displayed_notes()
        tune = self.panel.board.get("tune") or {}
        playing = self.phase == 2
        shift = tune.get("shift", 0) if playing else 0
        frame = tune.get("frame", 0)
        current, hz = pitch(tune)
        pad = 26 * scale
        title, detail = self.caption(shift)
        canvas.create_rectangle(0, 0, w, scale * 146, fill=PINE, outline="")
        label(pad, scale*27, self.heading(), 17, GOLD, "w", True)
        label(pad, scale*72, title, 38, WHITE, "w", True)
        label(pad, scale*118, detail, 17, MINT, "w")
        if self.phase in (1, 2):
            big = name(current) if hz else "—"
            small = "休符" if playing else "音を待っています"
            if hz:
                if playing:
                    small = f"約 {hz} Hz"
                else:
                    cents = round(1200 * log2(hz / 440) - 100 * (current - 69))
                    offset = f"{cents:+d}" if cents else "±0"
                    small = f"{hz} Hz　{offset} セント"
        else:
            end = max((a+b for a, b, _ in notes), default=0)
            big = f"{len(notes)} 音" if end else "5 秒"
            small = f"{end/FPS:.1f} 秒" if end else "歌える長さ"
        label(w-pad, scale*62, big, 43, GOLD, "e", True)
        label(w-pad, scale*111, small, 21, WHITE, "e", True)

        # Keep the same rows during replay unless a note leaves the singer's range.
        if playing:
            notes = [(a, b, sung_key(m, shift)-shift) for a, b, m in notes]
        guide = ()
        if self.guide.get() and self.practice.attempted and self.editable() and not self.loaded:
            guide = overlay(self.practice.reference, self.practice.score)
        keys = [m for _, _, m in notes] + [m for _, _, m in guide]
        if current is not None:
            keys.append(current - shift)
        if self.center is None and keys:
            self.center = keys[0]
        center = self.center if self.center is not None else 66
        low, high = min([center-7] + keys), max([center+7] + keys)
        top, bottom = 166*scale, h - 38*scale
        left, right = 82*scale, w - 35*scale
        row = (bottom - top) / (high - low + 1)
        self.staff = left, right, top, bottom, high, row

        def x(t):
            return left + (right-left) * min(t / (FPS*SECONDS), 1)

        def y(m):
            return top + (high-m+0.5) * row

        for m in range(low, high+1):
            key = m + shift
            sharp = "♯" in NAMES[key % 12]
            canvas.create_rectangle(pad/2, y(m)-row/2, right, y(m)+row/2,
                                    fill="#e4eee8" if sharp else WHITE, outline="")
            if not sharp and (row >= 14*scale or key % 12 in (0, 7)):
                label(left-10*scale, y(m), name(key), 14, PINE, "e", key % 12 == 0)
        for i in range(SECONDS+1):
            pos = x(i * FPS)
            canvas.create_line(pos, top, pos, bottom, fill="#c1d6cb")
            label(pos, bottom+20*scale, f"{i} 秒", 15, PINE)
        selected = self.selection()
        hide_playhead = self.previewing_reference or (self.comparing and (self.loaded or self.editor.modified))
        sounding = set() if hide_playhead else self.player.active
        for index, (start, duration, midi) in enumerate(notes):
            a, b = x(start), x(start+duration)
            active = playing and start <= frame < start+duration
            chosen = selected and selected[0] <= index <= selected[1]
            color = RED if active or chosen else GREEN
            if self.player.playing:
                color = RED if index in sounding else GREEN
            if playing and start > frame:
                color = "#507e70"
            radius = max(1, min(row*0.43, (b-a-3)/2))
            canvas.create_line(a+radius+1, y(midi), b-radius-1, y(midi),
                               width=2*radius, capstyle="round", fill=color, tags=(f"note:{index}",))
            if row >= 15*scale and b-a > 52*scale:
                label((a+b)/2, y(midi), NAMES[(midi+shift) % 12], 13, WHITE, bold=True)
        for start, duration, midi in guide:
            cy = y(midi)
            canvas.create_rectangle(x(start), cy-row*.45, x(start+duration), cy+row*.45,
                                    outline="#7450a8", width=max(1, 2*scale), dash=(4, 2),
                                    tags=("reference",))
        if self.phase in (1, 2):
            pos = x(frame)
            canvas.create_line(pos, top-5*scale, pos, bottom, fill=RED, width=max(1, 2*scale))
            canvas.create_polygon(pos-7*scale, top-9*scale, pos+7*scale, top-9*scale,
                                  pos, top+2*scale, fill=RED)
            if current is not None:
                cy, r = y(current-shift), 7*scale
                canvas.create_oval(pos-r, cy-r, pos+r, cy+r, fill=GOLD, outline=RED, width=2)
