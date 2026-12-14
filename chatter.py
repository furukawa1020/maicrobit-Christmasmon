"""自動おしゃべりの順番と、音声での休止・再開。"""

import random
import re
import unicodedata

from banter import LINES
from board import FIRST_QUIP
from carols import SPARK, BELLS, REPEAT_PATTERN

SONGS = {14: SPARK, 5: BELLS}
QUIPS = dict(enumerate(LINES.values(), FIRST_QUIP))


def tune_request(text):
    key = re.sub(r"[\s、。!?！？,.…〜～♪]+", "", unicodedata.normalize("NFKC", text))
    key = re.sub(r"^(?:ねえ|ねぇ)?(?:(?:サンタ|さんた)(?:もん|モン|さん))?", "", key)
    key = re.sub(r"(?:(?:ください|下さい|ほしい|欲しい|お願い)|よ|ね)+$", "", key)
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
        self.previous = None
        self.until_song = 2
        self.song = 14

    def next_clip(self):
        if not self.until_song:
            self.until_song = random.choice((2, 3))
            clip, self.song = self.song, 5 if self.song == 14 else 14
            return clip
        if not self.remaining:
            self.remaining = list(QUIPS)
            random.shuffle(self.remaining)
            if self.previous is None:
                self.remaining.remove(FIRST_QUIP)
                self.remaining.append(FIRST_QUIP)
            elif self.remaining[-1] == self.previous:
                self.remaining.reverse()
        self.until_song -= 1
        self.previous = self.remaining.pop()
        return self.previous
