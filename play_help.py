"""よく使う実演例を、送信前に確認できる入力欄へ移す。"""

import tkinter as tk
import unicodedata
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from tkinter import filedialog


EXAMPLES = (
    ("三択クイズ", "クリスマスクイズを出して"),
    ("数当て", "数当てゲーム"),
    ("じゃんけん", "じゃんけん、チョキ！"),
    ("勝敗の確認", "じゃんけんの成績は？"),
    ("選べる物語", "クリスマスの物語を聞かせて"),
    ("お願いごと", "欲しいものリストに絵本を追加して"),
    ("歌のリクエスト", "おまかせで一曲"),
    ("鼻歌のまね", "耳コピして"),
    ("手で光を隠す", "明るさゲーム"),
    ("傾きを保つ", "バランスゲーム"),
    ("本体の測定", "温度と明るさは？"),
    ("独り言の調整", "独り言の間隔を10秒にして"),
    ("説明中の休止", "1分30秒だけ静かにして"),
    ("自動で歌う", "自動おしゃべりを歌だけにして"),
    ("自動で話す", "自動おしゃべりを独り言だけにして"),
    ("歌と独り言", "自動おしゃべりを両方に戻して"),
    ("ベルの順番を復唱", "記憶ゲーム"),
    ("磁場の変化を探す", "宝探しゲーム"),
    ("合図で手をかざす", "反応ゲーム"),
    ("自己ベスト", "反応ゲームの記録は？"),
    ("長短をまねる", "光の合図ゲーム"),
    ("雪玉を転がす", "雪玉迷路"),
    ("回数ぴったり", "ふりふりゲーム"),
    ("ゆっくり質問する", "聞き取りの待ち時間を長くして"),
    ("ゆっくり返事する", "ゆっくり話して"),
    ("早口で返事する", "早口で話して"),
    ("いつもの速さ", "話す速さを元に戻して"),
    ("回数で止める", "自動おしゃべりを2回だけして"),
    ("持ち歌を確認", "どんな歌が歌えるの？"),
    ("直前の曲名", "さっきの曲のタイトルは？"),
    ("歌詞を予習", "ジングルベルの歌詞だけ見せて"),
    ("交替の合図", "1分30秒のタイマー"),
    ("残りを確認", "タイマーの残り時間は？"),
    ("合図を解除", "タイマーを止めて"),
    ("傾けて曲を選ぶ", "選曲ゲーム"),
    ("4回の手拍子", "手拍子ゲーム"),
    ("だるまさんがころんだ", "ストップゲーム"),
    ("質問の後に待つ", "返事を8秒待って"),
    ("歌を増やす", "独り言1回ごとに歌って"),
    ("進行を止める", "タイマーを一時停止"),
    ("続きから計る", "タイマーを再開"),
    ("時間を延ばす", "タイマーを30秒延長して"),
    ("傾けて順番を再現", "方向記憶ゲーム"),
    ("サンタの配達", "配達ゲーム"),
    ("体内時計に挑戦", "3秒ゲーム"),
    ("会場に問いかける", "自動おしゃべりを質問だけにして"),
    ("おしゃべりの設定を確認", "自動おしゃべりの設定は？"),
    ("歌詞から曲名を探す", "星がふるってどの曲？"),
    ("傾けて輪を描く", "リースゲーム"),
    ("傾けて4音を作る", "ベル作曲"),
    ("作曲したベルを重ねる", "ベルを輪唱して"),
    ("手の影でリズムを演奏", "光のドラム"),
    ("独り言の聞き直し", "さっきの独り言をもう一度"),
    ("光のリズムを再演", "ドラムをもう一度"),
    ("二人の演奏を合わせる", "ベルとドラムを合奏して"),
    ("声でベルを作曲", "ベルでドミソラを演奏して"),
    ("ベルのテンポを指定", "ベルをテンポ90で演奏して"),
    ("旗の間を滑る", "スラロームゲーム"),
    ("リズムを作る", "8分割で3回ドラム"),
    ("違う拍子を重ねる", "3対4のリズム"),
    ("打点を採点", "ドラムのテンポは？"),
    ("ドラムの拍を揃える", "ドラムを揃えて"),
    ("ハーモニー", "ベルをハモって"),
    ("ベルの返歌", "ベルで返事して"),
    ("スイング", "ベルをスイングして"),
    ("ベルを移調", "ベルを3半音上げて"),
    ("一人目の音を残す", "ベルを預けて"),
    ("二人分のベル", "二人のベルを合奏して"),
    ("氷の上を滑らせる", "カーリングゲーム"),
    ("影でSOS", "モールスゲーム"),
    ("雪を受け止める", "雪キャッチゲーム"),
    ("雪だるまを支える", "雪だるまゲーム"),
    ("一周して逆回転", "八の字ゲーム"),
    ("二人でリズムを渡す", "リズムリレー"),
    ("傾きと影で金庫を開ける", "金庫ゲーム"),
    ("3種目に挑戦", "クリスマス大会"),
    ("影を半分に", "影合わせゲーム"),
)


def decode_plan(raw):
    if len(raw) > 65536:
        raise ValueError("実演順のファイルが大きすぎます。")
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("対応していない実演順ファイルです。")
    phrases = data.get("examples")
    if not isinstance(phrases, list) or not 1 <= len(phrases) <= 200:
        raise ValueError("例文を1〜200件指定してください。")
    known = {item[1]: item for item in EXAMPLES}
    if any(not isinstance(line, str) or line not in known for line in phrases):
        raise ValueError("登録されていない例文があります。")
    return [known[line] for line in phrases]


def save_plan(path, examples):
    path = Path(path)
    raw = json.dumps({"version": 1, "examples": [item[1] for item in examples]},
                     ensure_ascii=False, indent=2).encode("utf-8")
    decode_plan(raw)
    tmp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(raw)
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


class PlayHelp:
    def __init__(self, panel):
        self.panel = panel
        self.win = None
        self.plan = []
        self.used = []

    def show(self, event=None):
        if self.win is not None:
            self.win.lift()
            self.choices.focus_set()
            return "break"
        p = self.panel
        w = self.win = tk.Toplevel(p.root)
        w.title("サンタもんの遊び方")
        w.transient(p.root)
        w.configure(bg=p.root["bg"], padx=p.px(16), pady=p.px(12))
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", self.close)
        p.label(w, "F4  音声の確認　 F6  感度　 F7  返事再生　 F8  録音　 Esc  取消", 10).pack(anchor="w")
        self.note = p.label(w, "例文を選んで入力欄に入れたら、編集して送信できます。", 10)
        self.note.pack(anchor="w", pady=p.px(7))
        line = tk.Frame(w, bg=w["bg"])
        line.pack(fill="x", pady=(0, p.px(7)))
        p.label(line, "例文を検索　", 10).pack(side="left")
        self.term = tk.StringVar(master=w)
        self.filter = tk.Entry(line, textvariable=self.term, font=p.face(11))
        self.filter.pack(side="left", fill="x", expand=True)
        self.filter.bind("<Return>", self.choose)
        self.filter.bind("<Down>", lambda _: self.choices.focus_set())
        box = tk.Frame(w)
        box.pack(fill="both", expand=True)
        self.choices = tk.Listbox(box, width=50, height=9, font=p.face(11), bd=0,
                                  activestyle="dotbox", exportselection=False,
                                  selectbackground="#176555", selectforeground="white")
        scroll = tk.Scrollbar(box, command=self.choices.yview)
        self.choices.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.choices.pack(fill="both", expand=True)
        self.term.trace_add("write", self.refresh)
        self.refresh()
        self.choices.bind("<Double-Button-1>", self.choose)
        self.choices.bind("<Return>", self.choose)
        self.filter.focus_set()
        actions = tk.Frame(w, bg=w["bg"])
        actions.pack(fill="x", pady=(p.px(8), p.px(4)))
        p.button(actions, "実演順に追加", self.register).pack(side="left")
        p.button(actions, "最後を外す", self.undo).pack(side="left", padx=p.px(4))
        self.restart = p.button(actions, "先頭に戻す", self.rewind)
        self.restart.pack(side="left")
        p.button(actions, "入力欄に入れる", self.choose).pack(side="right")
        self.sequence = tk.Listbox(w, height=3, font=p.face(10), exportselection=False)
        self.sequence.pack(fill="x")
        self.plan_tools = tk.Frame(w, bg=w["bg"])
        self.plan_tools.pack(fill="x", pady=p.px(3))
        p.button(self.plan_tools, "順番を保存", self.export_plan).pack(side="right")
        p.button(self.plan_tools, "開く", self.import_plan).pack(side="right")
        for label, step in (("↑ 上へ", -1), ("↓ 下へ", 1), ("選択を削除", 0)):
            p.button(self.plan_tools, label, lambda s=step: self.change_order(s)).pack(side="left")
        for binding, step in (("<Alt-Up>", -1), ("<Alt-Down>", 1), ("<Delete>", 0)):
            self.sequence.bind(binding, lambda event, s=step: self.change_order(s))
        p.label(w, "会話画面で F3 を押すと次の例文が入ります。送信は Enter です。", 10).pack(anchor="w")
        self.refresh_plan()
        return "break"

    def refresh_plan(self):
        if self.win is None:
            return
        self.sequence.delete(0, "end")
        self.restart.configure(state="normal" if self.used else "disabled")
        for index, (name, phrase) in enumerate(self.plan, 1):
            self.sequence.insert("end", f"{index}. {name}　「{phrase}」")

    def export_plan(self):
        items = self.used + self.plan
        if not items:
            self.note.configure(text="先に例文を実演順に追加してね。")
            return
        path = filedialog.asksaveasfilename(parent=self.win, title="実演順を保存",
                                           defaultextension=".json", filetypes=[("実演順", "*.json")])
        if not path:
            return
        try:
            save_plan(path, items)
        except (OSError, ValueError) as error:
            self.note.configure(text=f"保存できません。{error}")
            return
        self.note.configure(text=f"使った分を含めて{len(items)}件の順番を保存しました。")

    def import_plan(self):
        path = filedialog.askopenfilename(parent=self.win, title="実演順を開く",
                                          filetypes=[("実演順", "*.json")])
        if not path:
            return
        try:
            with open(path, "rb") as f:
                items = decode_plan(f.read(65537))
        except (OSError, ValueError, RecursionError):
            self.note.configure(text="実演順を読み込めません。別の保存ファイルを選んでください。")
            return
        self.used.clear()
        self.plan = items
        self.refresh_plan()
        self.note.configure(text=f"{len(items)}件の実演順を読み込みました。先頭から始められます。")

    def change_order(self, step):
        selected = self.sequence.curselection()
        if not selected:
            self.note.configure(text="下の実演順から変更したい行を選んでね。")
            return "break"
        index = selected[0]
        target = index + step
        if not 0 <= target < len(self.plan):
            return "break"
        item = self.plan.pop(index)
        if step:
            self.plan.insert(target, item)
        self.refresh_plan()
        if self.plan:
            target = min(target, len(self.plan) - 1)
            self.sequence.selection_set(target)
            self.sequence.activate(target)
            self.sequence.see(target)
        self.sequence.focus_set()
        return "break"

    def register(self):
        selection = self.choices.curselection()
        if selection:
            self.plan.append(self.visible[selection[0]])
            self.refresh_plan()
            self.sequence.see("end")

    def undo(self):
        if self.plan or self.used:
            (self.plan or self.used).pop()
            self.refresh_plan()
            self.sequence.see("end")

    def rewind(self):
        self.plan[:0] = self.used
        self.used.clear()
        self.refresh_plan()
        if self.win is not None:
            self.note.configure(text="実演の先頭に戻りました。会話画面のF3で呼び出せます。")

    def clear_plan(self):
        self.plan.clear()
        self.used.clear()
        self.refresh_plan()

    def previous_example(self, event=None):
        p = self.panel
        if not self.used:
            p.entry_label.configure(text="実演の先頭です。F3で最初の例文を呼び出します。")
        elif p.draft.get() not in ("", self.used[-1][1]):
            p.entry_label.configure(text="下書きを送るか消してからCtrl＋F3で戻れます。")
        else:
            self.plan.insert(0, self.used.pop())
            self.refresh_plan()
            p.draft.set("")
            p.entry_label.configure(text=f"F3で再実演　{self.plan[0][0]}")
        p.entry.focus_set()
        return "break"

    def next_example(self, event=None):
        p = self.panel
        if not self.plan:
            self.show()
            self.note.configure(text="実演が終わりました。「先頭に戻す」で繰り返せます。" if self.used
                                else "例文を選び「実演順に追加」を押してね。")
        elif p.draft.get():
            p.entry.focus_set()
            p.entry_label.configure(text="F3　下書きを送るか消してから次へ")
        else:
            example = self.plan.pop(0)
            self.used.append(example)
            _, phrase = example
            self.refresh_plan()
            p.draft.set(phrase)
            p.entry.icursor("end")
            p.entry.focus_set()
        return "break"

    def refresh(self, *_):
        def normalize(value):
            return unicodedata.normalize("NFKC", value).casefold()

        terms = normalize(self.term.get()).split()
        self.visible = [(name, phrase) for name, phrase in EXAMPLES
                        if all(t in normalize(name + " " + phrase) for t in terms)]
        self.choices.delete(0, "end")
        for name, phrase in self.visible:
            self.choices.insert("end", f"  {name}　「{phrase}」")
        if self.visible:
            self.choices.selection_set(0)
            self.choices.activate(0)
            self.note.configure(text=f"{len(self.visible)}件　例文を選ぶと入力欄で編集できます。")
        else:
            self.note.configure(text="該当なし。別の言葉で探してみてね。")

    def choose(self, event=None):
        selection = self.choices.curselection()
        if self.panel.draft.get():
            self.note.configure(text="下書きが残っています。入力欄を空にしてから選んでね。")
        elif selection:
            self.panel.draft.set(self.visible[selection[0]][1])
            self.panel.entry.icursor("end")
            self.close()
        return "break"

    def close(self, event=None):
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.panel.entry.focus_set()
        return "break"
