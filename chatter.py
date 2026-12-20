"""自動おしゃべりの順番と、音声での休止・再開。"""

import random
from pathlib import Path
import re
import unicodedata

from banter import LINES
from board import FIRST_QUIP
from carols import SPARK, BELLS, REPEAT_PATTERN

SONGS = {14: SPARK, 5: BELLS}
QUIPS = dict(enumerate(LINES.values(), FIRST_QUIP))
PROMPTS = tuple(n for n, text in QUIPS.items() if "？" in text or "言ってね" in text)


def repeat_quip(text):
    from play_requests import request_key
    return bool(re.fullmatch(r"(?:さっきの|今の|直前の)?(?:独り言|ひとりごと)を?"
                             r"(?:もう(?:一|1)(?:回|度)(?:聞かせて|言って)?|繰り返して|再生して)(?:ね|ください)?",
                             request_key(text)))


def call_response(clip, text):
    if clip not in QUIPS:
        return None
    prompt = tuple(LINES)[clip - FIRST_QUIP]
    answer = re.sub(r"[、。!?！？，,.\s♪]+", "", unicodedata.normalize("NFKC", text))
    if prompt == "echo" and answer in ("クリスマス", "くりすます", "メリークリスマス"):
        return "ぴったりそろったのだ！ スパークガレージから、メリークリスマス！"
    if prompt == "snowman":
        if answer in ("にんじん", "ニンジン", "人参", "にんじんがいい"):
            return "にんじんに決定！ トナカイにつまみ食いされないようにするのだ。"
        if answer in ("エビフライ", "えびふらい", "海老フライ", "エビフライがいい"):
            return "エビフライの鼻に決定！ 雪だるまがおいしそうなのだ。"
    if prompt == "gift" and answer in ("うん", "嬉しい", "うれしい", "はい"):
        return "やった！ 箱に空気穴を開けて待ってるのだ！"


def recording(clip):
    """Resolve only known onboard clips to their original PC recordings."""
    root = Path(__file__).with_name("voices")
    if clip in SONGS:
        song = SONGS[clip]
        return root / (song.stem + ".wav"), f"♪ {song.title}\n{song.lyrics}"
    if clip in QUIPS:
        return root / "banter" / (tuple(LINES)[clip - FIRST_QUIP] + ".wav"), QUIPS[clip]
    raise ValueError("収録されていない音声です。")


def tune_request(text):
    key = re.sub(r"[\s、。!?！？,.…〜～♪]+", "", unicodedata.normalize("NFKC", text))
    key = re.sub(r"^(?:ねえ|ねぇ)?(?:(?:サンタ|さんた)(?:もん|モン|さん))?", "", key)
    key = re.sub(r"(?:(?:ください|下さい|ほしい|欲しい|お願い)|よ|ね)+$", "", key)
    if re.fullmatch(r"(?:鼻歌|はなうた)モードを?(?:開始|スタート)(?:して)?"
                    r"|(?:(?:今|いま|これ)から(?:歌|うた)うから)?(?:耳|みみ)(?:コピ|こぴ)して(?:みて)?", key):
        return "mimic"
    if re.fullmatch(r"(?:(?:僕|ぼく|私|わたし)の)?(?:(?:鼻歌|はなうた|歌|メロディー?)を?)?"
                    r"(?:まね|真似|マネ)(?:して(?:みて)?|っこ(?:して)?)", key):
        return "mimic"
    # Route an explicit melody reference before generic song requests.
    play = r"(?:再生して|歌って|聞かせて|聴かせて|きかせて)"
    if re.fullmatch(r"(?:さっきの|今の)?(?:鼻歌|はなうた|メロディー?)を?"
                    rf"(?:{REPEAT_PATTERN}{play}?|{play})", key):
        return "reprise"
    return None


def mode_request(text):
    key = unicodedata.normalize("NFKC", text).lower()
    key = re.sub(r"[\s、。!?！？,.…〜～♪ー]+", "", key)
    key = re.sub(r"^(?:ねえ|ねぇ|おい)?(?:(?:サンタ|さんた)(?:もん|モン|さん))?", "", key)
    key = re.sub(r"(?:ください|下さい|お願い(?:します)?|ほしい|くれる|くれ|よ|ね)+$", "", key)
    switch = re.fullmatch(r"(?:自動)?おしゃべりを?(オン|オフ|on|off)(にして|して|に|で)?", key)
    if switch:
        if not switch[2] and text.rstrip().endswith(("?", "？")):
            return None
        return switch[1] in ("オン", "on")
    # The beginning of a name can be lost while the speaker is stopping.
    # A complete closing imperative is enough even after a garbled call.
    if re.search(r"(?:静かにして|しずかにして|静かにし[ろて]|黙って|だまって|しゃべらないで|喋らないで)$", key):
        return False
    if re.search(r"(?:また|もっと|ずっと)(?:しゃべって|喋って|話して|おしゃべりして|お話し?して)$", key):
        return True
    if re.fullmatch(r"(?:今は|ちょっと|少し|もう)?(?:静かに(?:して|しろ)?|しずかに(?:して)?|"
                    r"ずかにして|うるさい|おしゃべり(?:は|を)?(?:お休み|やめて|停止)|"
                    r"自動おしゃべり(?:を)?オフ|黙れ|ストップ|止まって|とまって)", key):
        return False
    if re.fullmatch(r"(?:また|もっと|どんどん|ずっと|勝手に|もう一度|もう1度|いっぱい|自由に)"
                    r"(?:しゃべって|喋って|話して|おしゃべりして|お話し?して)(?:いい|いいよ)?|"
                    r"(?:自動)?おしゃべり(?:を)?(?:再開|スタート)(?:して)?", key):
        return True
    return None


class Rotation:
    """Draw all 22 quips before repeating. Alternate songs independently."""

    def __init__(self):
        self.remaining = []
        self.questions = []
        self.last_question = None
        self.previous = None
        self.until_song = 2
        self.frequency = 0
        self.song = 14

    def set_frequency(self, count):
        self.frequency = count
        self.until_song = count or random.choice((2, 3))

    def _refill(self):
        # Reserve distinct slots after statements so the listener gets a turn,
        # including across the boundary between two runs through the quips.
        prompts, lines = [], []
        for clip in QUIPS:
            if clip in PROMPTS:
                prompts.append(clip)
            else:
                lines.append(clip)
        random.shuffle(lines)
        if self.previous is None:
            lines.remove(FIRST_QUIP)
            lines.insert(0, FIRST_QUIP)
        elif lines[0] == self.previous:
            lines.reverse()
        slots = random.sample(range(1, len(lines) + 1), len(prompts))
        for index, prompt in sorted(zip(slots, prompts), reverse=True):
            lines.insert(index, prompt)
        self.remaining = lines[::-1]

    def next_clip(self, mode="両方"):
        if mode == "質問":
            if not self.questions:
                self.questions = random.sample(PROMPTS, len(PROMPTS))
                if self.questions[-1] == self.last_question:
                    self.questions.reverse()
            self.last_question = self.questions.pop()
            return self.last_question
        if mode == "歌" or (mode == "両方" and not self.until_song):
            if mode == "両方":
                self.until_song = self.frequency or random.choice((2, 3))
            clip, self.song = self.song, 5 if self.song == 14 else 14
            return clip
        if not self.remaining:
            self._refill()
        if mode == "両方":
            self.until_song -= 1
        self.previous = self.remaining.pop()
        return self.previous
