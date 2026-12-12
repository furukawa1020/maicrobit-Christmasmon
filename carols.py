"""サンタもんの歌。声は VOICEVOX:ずんだもん。"""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Carol:
    stem: str
    title: str
    lyrics: str
    command: bytes


SPARK = Carol("spark", "スパークガレージの星",
              "スパークガレージ　星がふる\nぼくはサンタもん　メリークリスマス！", b"k")
BELLS = Carol("b", "ジングルベル",
              "ジングルベル　ジングルベル　星の空\nそりに乗りこみ　ぼくも飛ぶのだ！", b"j")


class Repertoire:
    def __init__(self):
        self.last = None

    def choose(self, text):
        key = unicodedata.normalize("NFKC", text).lower()
        key = re.sub(r"[\s、。!?！？,.…〜～♪「」『』ー]+", "", key)
        key = re.sub(r"^(?:ねえ|ねぇ|おい)?(?:(?:さんた|サンタ)(?:もん|モン|さん)(?!の))?", "", key)
        key = re.sub("唄|うた|ウタ|謡", "歌", key)
        key = key.replace("歌歌", "歌").replace("歌を歌", "歌")
        if re.search("ないで|なくて|やめ|止め|しない|いらない|要らない|禁止|歌わず|歌ったら|歌ってる|歌っていた", key):
            return None
        bells = re.search("ジングルベル|じんぐるべる|jinglebells?", key)
        spark = re.search("スパクガレジの星|すぱくがれじのほし|(?:サンタ|さんた)(?:もん|モン)の歌|テマソング", key)
        again = self.last and re.fullmatch("もう(?:一|1|いっ)(?:回|かい|度|ど)(?:お願い)?|アンコル|同じ曲", key)
        request = re.search(
            r"(?:歌って|歌つて|歌おう|歌いましょう|歌え)(?:みて|みせて|みよう)?"
            r"(?:下さい|ください|くれ(?:る|ない|ますか|ませんか)?|ほしい|欲しい|"
            r"もら(?:える|えますか|えませんか|ってもいい)|ちょうだい|お願い(?:します)?)?(?:よ|ね|な|のだ|ですか)?$"
            r"|(?:歌|曲|ソング|ジングルベル|の星)(?:を)?(?:聞かせて|聴かせて|きかせて|聞きたい|聴きたい|流して|お願い|演奏して|かけて)(?:ください|よ|ね|します)?$"
            r"|^(?:なんか|何か|なにか|クリスマスの?|お|サンタもんの)?(?:歌|一曲|1曲|もう一曲|もう1曲|別の曲|違う曲|もういっきょく|ソング)$",
            key)
        if again:
            return self.last
        if not request and not (bells and bells[0] == key or spark and spark[0] == key):
            return None
        if bells:
            self.last = BELLS
        elif spark or "オリジナル" in key:
            self.last = SPARK
        elif not self.last or not re.search("もう(?:一|1)(?:度|回)", key):
            self.last = BELLS if self.last == SPARK else SPARK
        return self.last
