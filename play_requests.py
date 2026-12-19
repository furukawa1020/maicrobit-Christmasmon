"""会話中の短い指示を、音声と文字入力で同じように扱う。"""

from math import hypot
import random
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class TimedPause:
    seconds: int


@dataclass(frozen=True)
class Countdown:
    operation: str
    seconds: int = 0


def countdown_request(text):
    key = request_key(text)
    if re.fullmatch(r"(?:タイマーの?)?(?:残り時間|あと何秒)(?:は|を教えて)?\??", key) and "タイマー" in key:
        return Countdown("status")
    if re.fullmatch(r"タイマーを?(?:止めて|キャンセル|取り消して|解除して)", key):
        return Countdown("cancel")
    if re.fullmatch(r"タイマーを?一時停止(?:して)?", key):
        return Countdown("pause")
    if re.fullmatch(r"タイマーを?(?:再開(?:して)?|続けて)", key):
        return Countdown("resume")
    adjust = re.fullmatch(r"タイマーを?([0-9一二三四五六七八九十]+)(分|秒)(?:だけ)?"
                          r"(延長|短縮|長く|短く)して(?:ください|ね)?", key)
    if adjust:
        units = short_number(adjust[1]) or 0
        seconds = units * (60 if adjust[2] == "分" else 1)
        if not 1 <= seconds <= 3600:
            return Countdown("invalid")
        return Countdown("adjust", seconds if adjust[3] in ("延長", "長く") else -seconds)
    match = re.fullmatch(r"(?:タイマーを?)?([0-9一二三四五六七八九十]+)(分|秒)"
                         r"(?:([0-9一二三四五六七八九十]+)秒)?(?:の?タイマー)?"
                         r"(?:を?(?:かけて|セットして|スタート|開始|にして))?", key)
    if not match or "タイマー" not in key:
        return None
    units = short_number(match[1]) or 0
    extra = short_number(match[3]) if match[3] else 0
    total = units * (60 if match[2] == "分" else 1) + (extra or 0)
    if (not units or (match[3] and match[2] != "分") or extra is None or extra >= 60
            or not 1 <= total <= 3600):
        return Countdown("invalid")
    return Countdown("start", total)


@dataclass(frozen=True)
class ReplySpeed:
    label: str
    scale: float


def speed_request(text):
    key = request_key(text)
    if re.fullmatch(r"(?:もう少し|もっと)?(?:ゆっくり|遅く)(?:話して|しゃべって|喋って)(?:ね|ください)?", key):
        return ReplySpeed("ゆっくり", .88)
    if re.fullmatch(r"(?:もう少し|もっと)?(?:速く|早く|早口で)(?:話して|しゃべって|喋って)(?:ね|ください)?", key):
        return ReplySpeed("速め", 1.3)
    if re.fullmatch(r"(?:話す速さ|話速|返事の速さ)を?(?:普通|標準|元)に(?:戻して|して)(?:ね|ください)?", key):
        return ReplySpeed("標準", 1.09)


@dataclass(frozen=True)
class AnswerWindow:
    seconds: int


def answer_window(text):
    key = request_key(text)
    if re.fullmatch(r"返事の待ち時間を?元に戻して", key):
        return AnswerWindow(4)
    match = re.fullmatch(r"(?:質問の後は)?返事を?([0-9一二三四五六七八九十]+)秒(?:間)?待って(?:ね|ください)?", key)
    if match:
        seconds = short_number(match[1]) or 0
        return AnswerWindow(seconds if 2 <= seconds <= 30 else 0)


@dataclass(frozen=True)
class SpeechPause:
    frames: int


def speech_pause_request(text):
    match = re.fullmatch(r"(?:聞き取り|聞きとり)の?待ち時間を?(短め?|長め?|短く|長く|標準|元)"
                         r"に?(?:して|戻して)(?:ね|ください)?", request_key(text))
    if match:
        return SpeechPause({"短": 25, "長": 80}.get(match[1][0], 45))


@dataclass(frozen=True)
class AutoCount:
    count: int


def auto_count_request(text):
    match = re.fullmatch(r"自動おしゃべりを?([0-9一二三四五六七八九十]+)回だけ"
                         r"(?:にして|して|お願い|流して)?(?:ね|ください)?", request_key(text))
    if match:
        n = short_number(match[1])
        return AutoCount(n if n and 1 <= n <= 20 else 0)


@dataclass(frozen=True)
class SongFrequency:
    count: int


def song_frequency(text):
    key = request_key(text)
    if re.fullmatch(r"(?:自動で)?歌う頻度を?元に戻して", key):
        return SongFrequency(0)
    match = re.fullmatch(r"独り言([0-9一二三四五六七八九十]+)回(?:おき|ごと)に歌って(?:ね|ください)?", key)
    if match:
        n = short_number(match[1]) or 0
        return SongFrequency(n if 1 <= n <= 10 else -1)


@dataclass(frozen=True)
class AutoSelection:
    mode: str


def auto_selection(text):
    match = re.fullmatch(r"自動おしゃべり(?:を|は)?(歌だけ|独り言だけ|質問だけ|両方|通常)"
                         r"に(?:して|戻して)(?:ください|ね)?", request_key(text))
    if match:
        return AutoSelection(match[1][:-2] if match[1].endswith("だけ") else "両方")


@dataclass(frozen=True)
class ChatterInterval:
    minimum: int


def interval_request(text):
    key = request_key(text)
    match = re.fullmatch(r"(?:自動おしゃべり|独り言)の?間隔を?"
                         r"(長く|ゆっくり|普通に|元に|[0-9一二三四五六七八九十]+秒に)"
                         r"(?:して|戻して)(?:ください|ね)?", key)
    if not match:
        return None
    mode = match[1]
    if mode in ("元に", "普通に"):
        return ChatterInterval(0)
    if mode in ("長く", "ゆっくり"):
        return ChatterInterval(10)
    seconds = short_number(mode[:-2])
    return ChatterInterval(seconds if seconds and 3 <= seconds <= 60 else -1)


def request_key(text):
    key = re.sub(r"[\s、。!！,.♪〜～]+", "", unicodedata.normalize("NFKC", text))
    return re.sub(r"^(?:ねえ|ねぇ)?(?:(?:サンタ|さんた)(?:もん|モン|さん))?", "", key)


def addressed_text(text):
    text = unicodedata.normalize("NFKC", text).strip()
    greeting = re.match(r"^(?:ね[えぇ][ 、,。!]*)?(?:サンタ|さんた)(?:もん|モン)"
                        r"(?:さん|くん|ちゃん)?[ 、,。!?:]*", text)
    if not greeting:
        return None
    rest = text[greeting.end():]
    if rest.startswith(("の", "が", "について", "って")):
        return None
    return rest or "こんにちは"


def asks_settings(text):
    return bool(re.fullmatch(r"(?:今の)?自動おしゃべりの?設定(?:は|を?教えて|を?確認して)?\??",
                             request_key(text)))


def asks_chatter_status(text):
    key = request_key(text).lower()
    return bool(re.fullmatch(
        r"(?:今|いま)?自動おしゃべり(?:は|って)?"
        r"(?:今|いま)?(?:(?:オン|オフ|on|off|有効|無効)(?:なの|ですか|かな|になってる|になってますか)?"
        r"|どうなってる|の状態(?:を教えて)?|休止中|あと何秒)\??", key)
        and not re.fullmatch(r"(?:今|いま)?自動おしゃべり(?:オン|オフ|on|off)", key))


def asks_reaction_score(text):
    return bool(re.fullmatch(r"(?:反応|反射神経|早押し)ゲームの?(?:成績|記録|自己ベスト|結果)"
                             r"(?:は|を教えて)?[?]?", request_key(text)))


def reaction_request(text):
    return bool(re.fullmatch(r"(?:反応|反射神経|早押し)ゲーム"
                             r"(?:を?(?:開始|スタート|始めて|しよう|やろう))?", request_key(text)))


def magnetic_request(text):
    return bool(re.fullmatch(r"(?:宝探し|たからさがし|磁場|磁気)ゲーム"
                             r"(?:を?(?:開始|スタート|始めて|しよう|やろう))?", request_key(text)))


def light_request(text):
    return bool(re.fullmatch(r"(?:明るさ|あかるさ|光|ひかり)ゲーム"
                             r"(?:(?:を)?(?:開始|スタート|始めて|しよう|やろう))?", request_key(text)))


HANDS = ("グー", "チョキ", "パー")
# The local recognizer sometimes loses the initial voiced consonant of
# グー or writes チョキ as 初期. Accept these only after a full game cue.
HAND_INDEX = {
    "グー": 0, "ぐー": 0, "ぐう": 0, "くー": 0, "クー": 0,
    "チョキ": 1, "ちょき": 1, "初期": 1,
    "パー": 2, "ぱー": 2, "ぱあ": 2,
}


def janken_reply(text, results=None):
    key = request_key(text)
    match = re.fullmatch(
        r"(?:最初はグー)?(?:じゃんけん|ジャンケン|じゃん拳)(?:ぽん|ポン)?"
        r"(?:(?:僕|ぼく|私|わたし)は)?(.+)", key)
    if not match or match[1] not in HAND_INDEX:
        return None
    player = HAND_INDEX[match[1]]
    santa = random.randrange(len(HANDS))
    # Each hand beats the one that follows it, including paper vs rock.
    outcome = (player - santa) % 3
    if results is not None:
        results[outcome] += 1
    result = ("あいこ", "ぼくの勝ち", "きみの勝ち")[outcome]
    return f"ぼくは{HANDS[santa]}！{result}なのだ！"


QUIZZES = (
    ("そりを引く動物は", ("ウサギ", "トナカイ", "キツネ"), 2),
    ("ぼくの住んでいる場所は", ("スパークガレージ", "月", "海の底"), 1),
    ("ツリーのてっぺんで光るのは", ("靴下", "そり", "星"), 3),
    ("ぼくの基板のLEDは何個", ("五個", "二十五個", "百個"), 2),
)


class Activities:
    """Per-conversation games. Owned by the single speech worker."""

    def __init__(self):
        self.results = [0, 0, 0]
        self.secret = None
        self.guesses = 0
        self.quiz = None
        self.memory = ""

    def extend_memory(self):
        self.memory += str(random.randint(1, 9))
        return "ベルの順番をまねしてね！ " + "、".join(self.memory) + "！"

    def remember_digits(self, key):
        count = len(self.memory) - 1
        if key in ("記憶ゲーム終了", "記憶ゲームをやめる", "ギブアップ", "やめる"):
            self.memory = ""
            return f"ここまで！ {count}回正解したのだ。"
        digits = re.sub(r"^(?:答えは|じゃあ)", "", key).removesuffix("です")
        digits = digits.translate(str.maketrans("〇一二三四五六七八九", "0123456789"))
        for digit, name in enumerate(("ぜろ", "いち", "に", "さん", "よん", "ご", "ろく", "なな", "はち", "きゅう")):
            digits = digits.replace(name, str(digit))
        if not re.fullmatch("[0-9]+", digits):
            return None
        if digits != self.memory:
            answer, self.memory = "、".join(self.memory), ""
            return f"おしい！ 正しい順番は{answer}。{count}回正解したのだ！"
        if len(self.memory) == 6:
            self.memory = ""
            return "6回連続正解！ クリスマスのベルを全部覚えたのだ！"
        return f"{count + 1}回正解！ " + self.extend_memory()

    def quiz_answer(self, key):
        question, choices, correct = self.quiz
        if key in ("ギブアップ", "答えを教えて", "クイズ終了", "クイズをやめる"):
            self.quiz = None
            return f"答えは{choices[correct - 1]}なのだ！"
        answer = re.sub(r"^(?:答えは|じゃあ)", "", key)
        answer = re.sub(r"(?:だと思う|です|だ|かな)$", "", answer)
        if answer in choices:
            index = choices.index(answer) + 1
        else:
            match = re.fullmatch(r"([0-9一二三四五六七八九十]+)番?", answer)
            if not match:
                return None
            index = short_number(match[1])
            if index not in (1, 2, 3):
                return "1番、2番、3番のどれかで答えてね！"
        self.quiz = None
        verdict = "正解" if index == correct else "おしい"
        return f"{verdict}！答えは{correct}番の{choices[correct - 1]}なのだ！"

    def guess(self, key):
        if key in ("ギブアップ", "答えを教えて", "数当てをやめる", "数当て終了"):
            answer, self.secret = self.secret, None
            return f"正解は{answer}だったのだ。また遊ぼうね！"
        match = re.fullmatch(r"(?:答えは|じゃあ)?([0-9〇一二三四五六七八九十]+)(?:番|だ|です|かな)?", key)
        if not match:
            return None
        number = short_number(match[1])
        if number is None or not 1 <= number <= 20:
            return "1から20の数を言ってほしいのだ。"
        self.guesses += 1
        if number == self.secret:
            self.secret = None
            return f"正解は{number}！{self.guesses}回で当てたのだ！"
        hint = "大きい" if number < self.secret else "小さい"
        return f"{number}よりも{hint}のだ！"

    def reply(self, text):
        key = request_key(text).rstrip("?")
        if re.fullmatch(r"(?:クリスマスの?)?記憶(?:力)?ゲーム(?:を?(?:始めて|しよう|やろう|開始))?", key):
            self.secret = self.quiz = None
            self.memory = ""
            return self.extend_memory()
        if re.fullmatch(r"(?:クリスマス|三択|3択)クイズ(?:を?(?:始めて|出して|しよう|やろう))?", key):
            self.memory = ""
            self.secret = None
            self.quiz = random.choice(QUIZZES)
            question, choices, _ = self.quiz
            return question + "？" + "、".join(f"{i}番、{v}" for i, v in enumerate(choices, 1)) + "！"
        if re.fullmatch(r"(?:数当て|かずあて|数あて)ゲーム(?:を?(?:始めて|やろう|しよう|開始))?", key):
            self.memory = ""
            self.quiz = None
            self.secret = random.randint(1, 20)
            self.guesses = 0
            return "1から20で、ぼくが選んだ数を当ててね！"
        if self.memory:
            result = self.remember_digits(key)
            if result:
                return result
            self.memory = ""
        if self.quiz is not None:
            result = self.quiz_answer(key)
            if result:
                return result
        if self.secret is not None:
            result = self.guess(key)
            if result:
                return result
        if re.fullmatch(r"(?:じゃんけん|ジャンケン)の?(?:成績|勝敗|結果|戦績)(?:は|を教えて)?", key):
            draws, losses, wins = self.results
            if not sum(self.results):
                return "まだ対戦していないのだ。じゃんけん、グーって言ってね！"
            return f"きみは{wins}勝{losses}敗、あいこは{draws}回なのだ！"
        return janken_reply(text, self.results)


class LightGame:
    """Wait for a lit board, a hand over the LEDs, then light again."""

    title = "明るさゲーム"
    intro = "LEDを手で覆って、合図で離すと歌うのだ！"
    success = "光が戻った！"

    def __init__(self, now):
        self.deadline = now + 20
        self.last_sample = now
        self.reference = 0
        self.dim_since = None
        self.covered = False

    @property
    def hint(self):
        if not self.reference:
            return "まずは本体のLEDを明るい方に向けてね。"
        if self.covered:
            return "今だ！ 手を離して明るくしてね。"
        return "LEDに触れず、手で光をさえぎってね。"

    def sample(self, now, frame):
        light = frame.light
        # The same reading arrives in many consecutive 20 ms USB frames.
        # Qualify a shadow by elapsed time, never by a packet count.
        if now - self.last_sample > .6:
            self.reference = 0
            self.dim_since = None
            self.covered = False
        self.last_sample = now
        if not self.reference:
            if light >= 55:
                self.reference = light
        elif self.covered:
            return light >= self.reference * .65
        elif light <= self.reference * .25:
            if self.dim_since is None:
                self.dim_since = now
            elif now - self.dim_since >= .3:
                self.covered = True
        else:
            self.dim_since = None
        return False


def balance_request(text):
    return bool(re.fullmatch(r"(?:バランス|傾き|かたむき)ゲーム(?:を?(?:開始|始めて|やろう|しよう))?",
                             request_key(text)))


class BalanceGame:
    """Hold the board flat, tilted, then flat. Acceleration is in milli-g."""

    title = "バランスゲーム"
    intro = "水平、ななめ、水平。合図に合わせて止めてね！"
    success = "ぴたっと止まった！"
    prompts = ("本体を水平にして止めてね。", "ゆっくり45度くらい傾けて止めてね。", "最後にもう一度水平に！")

    def __init__(self, now):
        self.deadline = now + 25
        self.step = 0
        self.anchor = None
        self.last_sample = now

    @property
    def hint(self):
        return f"{self.step + 1}/3　{self.prompts[self.step]}"

    def sample(self, now, frame):
        vector = frame.x, frame.y, frame.z
        norm = hypot(*vector)
        vertical = abs(frame.z) / norm if norm else 0
        on_target = .5 <= vertical <= .82 if self.step == 1 else vertical >= .94
        if now - self.last_sample > .3:
            self.anchor = None
        self.last_sample = now
        if not on_target or not 870 <= norm <= 1130:
            self.anchor = None
        elif self.anchor is None or hypot(*(a - b for a, b in zip(vector, self.anchor))) > 140:
            self.anchor = vector
            self.since = now
        elif now - self.since >= .55:
            if self.step == 2:
                return True
            self.step += 1
            self.anchor = None
        return False


def short_number(number):
    """Parse decimal digits or a conventional one/two digit kanji number."""
    digits = "〇一二三四五六七八九"
    if number.isdecimal():
        return int(number)
    if len(number) == 1 and number in digits:
        return digits.index(number)
    if re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?", number):
        tens, ones = number.split("十")
        return 10 * digits.index(tens or "一") + digits.index(ones or "〇")
    return None


def pause_seconds(text):
    """None is ordinary speech. Zero is a request with an invalid duration."""
    key = request_key(text).rstrip("?")
    match = re.fullmatch(
        r"(?:今から)?([0-9]+|[〇一二三四五六七八九十]+)(秒|分)(?:([0-9]+|[〇一二三四五六七八九十]+)秒)?間?(?:だけ)?"
        r"(?:静かにし[てろ]|しずかにし[てろ]|黙って|だまって|しゃべらないで|喋らないで|おしゃべりを?休んで)"
        r"(?:ください|下さい|お願い(?:します)?|ほしい|くれる|くれ|よ|ね)*", key)
    if not match:
        # Never turn an unrecognised duration into a permanent OFF.
        if re.search(r"(?:[0-9一二三四五六七八九十百半]+)(?:秒|分|時間)", key):
            from chatter import mode_request
            if mode_request(text) is False:
                return 0
        return None
    number, unit, tail = match.groups()
    count = short_number(number)
    extra = short_number(tail) if tail else 0
    if count is None or extra is None or extra >= 60 or (tail and unit != "分"):
        return 0
    seconds = count * (60 if unit == "分" else 1) + extra
    return seconds if 1 <= seconds <= 300 else 0
