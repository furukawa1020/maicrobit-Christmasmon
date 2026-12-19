"""サンタもんの歌。声は VOICEVOX:ずんだもん。"""

from dataclasses import dataclass
import random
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


_BELLS_NAME = r"(?:ジングルベル|じんぐるべる|jinglebells?)"
_SPARK_NAME = r"(?:スパクガレジの星|すぱくがれじのほし|(?:サンタ|さんた)(?:もん|モン)の歌|テマソング)"
_TITLE = rf"(?:{_BELLS_NAME}|{_SPARK_NAME})"
_LYRIC_REQUEST = r"(?:(?:の|っていう|が入った)(?:曲|歌)|を歌って)"
REPEAT_PATTERN = r"(?:もう(?:一|1)(?:回|かい|度|ど)|もういっ(?:回|かい)|もういち(?:度|ど)|もっかい)"
_ENCORE = rf"(?:{REPEAT_PATTERN}|アンコル|同じ(?:曲|歌))"


class Repertoire:
    def __init__(self):
        self.last = None

    def lyrics_preview(self, text):
        key = self.key(text)
        match = re.fullmatch(rf"({_TITLE}|(?:さっき|今|直前)の(?:歌|曲))?の?歌詞(?:だけ)?"
                             r"(?:を)?(?:見せて|表示して|教えて|確認したい)(?:ください|ね)?", key)
        if not match:
            return None
        name = match[1] or ""
        song = BELLS if re.fullmatch(_BELLS_NAME, name) else (
            SPARK if re.fullmatch(_SPARK_NAME, name) else self.last)
        if song is None:
            return "曲名も一緒に教えてね。「ジングルベルの歌詞を見せて」みたいに！"
        return f"♪ {song.title}\n{song.lyrics}"

    def describe(self, text):
        fragment = re.fullmatch(r"(.+?)(?:って(?:どの曲|何の歌|どの歌)|が入ってる曲は|が出てくる歌は)"
                                r"(?:かな|ですか)?", self.key(text))
        if fragment:
            phrase = fragment[1]
            if len(phrase) < 3:
                return "もう少し長く歌詞を教えてね！"
            found = [song for song in (SPARK, BELLS) if phrase in self.key(song.lyrics)]
            if len(found) == 1:
                return f"その歌詞は『{found[0].title}』なのだ！"
            if found:
                return "両方に出てくるよ。続きの歌詞も教えてね！"
            return "ぼくの持ち歌にはその歌詞が見つからなかったのだ。"
        key = unicodedata.normalize("NFKC", text)
        key = re.sub(r"[\s、。!?！.,♪]", "", key)
        key = re.sub(r"^(?:ねえ)?(?:サンタもん|さんたもん)?", "", key)
        if re.fullmatch(r"(?:(?:何|なに|どんな歌|どんな曲)(?:が|を)?(?:歌|うた)える(?:の)?"
                        r"|(?:歌える曲|歌える歌|持ち歌|曲の一覧)(?:は|を?教えて)?)", key):
            return f"『{SPARK.title}』と『{BELLS.title}』を歌えるのだ！"
        if re.fullmatch(r"(?:今|さっき|直前)の(?:曲|歌)(?:の(?:名前|題名|タイトル|曲名))?"
                        r"(?:は|って|を教えて|は何|って何|はなに|ってなに)?", key):
            if self.last:
                return f"さっきの曲は『{self.last.title}』なのだ！"
            return "まだ歌ってないのだ。「歌って」って頼んでね！"

    @staticmethod
    def key(text):
        key = unicodedata.normalize("NFKC", text).lower()
        key = re.sub(r"[\s、。!?！？,.…〜～♪「」『』ー]+", "", key)
        key = re.sub(r"^(?:ねえ|ねぇ|おい)?(?:(?:さんた|サンタ)(?:もん|モン|さん)(?!の))?", "", key)
        key = re.sub("唄|うた|ウタ|謡", "歌", key)
        return key.replace("歌歌", "歌").replace("歌を歌", "歌")

    def choose(self, text):
        key = self.key(text)
        # Only discard a negated title if another known title follows.
        correction = re.match(rf"{_TITLE}(?:じゃ|では)なくて?", key)
        if correction:
            key = key[correction.end():]
            if not re.match(_TITLE, key):
                return None
        if re.search("ないで|なくて|やめ|止め|しない|いらない|要らない|禁止|歌わず|歌ったら|歌ってる|歌っていた(?!だ)", key):
            return None
        if re.fullmatch(r"(?:曲は?)?(?:おまかせ|お任せ|ランダム)(?:で|に)?"
                        r"(?:(?:一|1)曲|歌を?)?(?:歌って|選んで|お願い(?:します)?)?(?:ください|よ|ね)?", key):
            self.last = random.choice((SPARK, BELLS))
            return self.last
        bells = re.search(_BELLS_NAME, key)
        spark = re.search(_SPARK_NAME, key)
        again = self.last and re.fullmatch(rf"{_ENCORE}(?:お願い(?:します)?)?", key)
        request = re.search(
            r"(?:歌って|歌つて|歌おう|歌いましょう|歌え)(?:みて|みせて|みよう)?"
            r"(?:(?:下さい|ください)(?:ませんか)?|くれ(?:(?:る|ない)(?:かな)?|ますか|ませんか)?|ほしい|欲しい|"
            r"(?:いただ|頂)け(?:ますか|ませんか)|"
            r"もら(?:える(?:かな)?|えますか|えませんか|ってもいい)|ちょうだい|お願い(?:します)?)?(?:よ|ね|な|のだ|ですか)?$"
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
        # Use distinctive lines only in requests, after explicit song titles.
        elif re.match(r"(?:(?:そり|ソリ|橇)に乗り(?:こ|込)み|(?:ぼく|僕)も飛ぶのだ|星の空)"
                      + _LYRIC_REQUEST, key):
            self.last = BELLS
        elif re.match(r"(?:星が(?:ふ|降)る|(?:ぼく|僕)はサンタもん)" + _LYRIC_REQUEST, key):
            self.last = SPARK
        elif not self.last or not re.search(_ENCORE, key):
            self.last = BELLS if self.last == SPARK else SPARK
        return self.last
