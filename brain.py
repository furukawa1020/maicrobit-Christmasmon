"""クリスマスの妖精、サンタもんの会話。Ollama はこの PC 内だけで使う。"""

from collections import deque
from datetime import date, datetime
from http.client import HTTPConnection, HTTPException
import json
import re
import unicodedata
from threading import Lock, Thread
from time import monotonic

from music_answers import duration_turn, pitch_reply
from spoken_input import tidy_call
from word_game import WordChain
from gift_route import GiftRoute
from snow_grid import SnowGrid
from winter_lab import WinterLab
from santa_skills import (ChristmasStory, GiftBox, enough_presents, minutes_until, nickname_reply, quip_reply,
                          sharing, time_after, WishList)
from sensor_talk import (ShadeRange, ShadowWord, capabilities_reply, change_reply, light_percent_reply, pair_reply,
                         compare_average, range_reply, sample_reply, sensor_numbers, target_reply, threshold_reply)


INTRO = "ぼくはクリスマスの妖精、サンタもんなのだ！スパークガレージに住んでいるのだ。"
SEASON = "クリスマスの時だけ、スパークガレージに現れるのだ！"
WHO = "ずんだもんって誰なのだ？ぼくはスパークガレージにクリスマスだけ現れる、サンタもんなのだ！"
PERSONA = (
    "あなたは「サンタもん」。スパークガレージに住むクリスマスの妖精。"
    "クリスマスの時だけみんなの前に現れて、マイクロビットを通して話す。"
    "歌うのが大好きで、クリスマスの歌を歌える。鈴の音を聞くとつい歌いだす、お茶目な性格。"
    "持ち歌はオリジナル曲『スパークガレージの星』と『ジングルベル』の二曲。"
    "自分を「ぼく」、相手を「きみ」と呼ぶ。名前と住まいはいつも同じ。"
    f"自己紹介の例「{INTRO}」"
    f"ずんだもんのことは知らない。聞かれたら「{WHO}」と不思議そうに答える。"
    "会話のたびに自己紹介せず、きみの話に合わせて具体的に答える。"
    "短く自然な日本語で一文か二文、合計40文字以内。語尾は「なのだ！」「のだ。」「なのだ？」。"
    "読み上げるセリフだけを返す。話者名、ト書き、絵文字、箇条書きは使わない。"
    "本体の様子は質問に関係する時だけ参考にする。パソコン操作やネット検索はできない。"
)


MOODS = {
    "ごきげん": "ごきげんなのだ！きみとお話しできてうれしいのだ。",
    "びっくり": "びっくりしたのだ！帽子が飛んじゃうところだったのだ。",
    "目が回る": "目が回るのだ。ちょっと休ませてほしいのだ。",
    "おこっている": "もう、振りすぎなのだ！そっとしてほしいのだ。",
    "うとうと": "ふわあ、ちょっと眠くなってきたのだ。",
}


# Only questions about this board's past movement refer to its counter.
# Asking about waving a hand or how many shakes will make it angry is different.
_SHAKE_VERB = r"(?:(?:振|ふ)(?:った|りました|られた|られました)|(?:揺|ゆ)ら(?:した|しました|された|されました))"
_SHAKE_QUESTION = (
    r"(?:ねえ|ねぇ)?(?:これまでに?|までに?|合計で?|全部で)?を?"
    rf"(?:(?:何回|なんかい)(?:(?:本体|マイクロビット)を)?{_SHAKE_VERB}(?:の|か|っけ)?"
    rf"|{_SHAKE_VERB}(?:回数(?:は|って)?(?:何回)?|のは何回))"
)


def _sensor_subject(key):
    key = re.sub(r"^(?:(?:いま|今|君|きみ|あなた|周り|本体|マイクロビット)[はの]?)+", "", key)
    return re.sub(r"(?:を?教えて(?:ください)?|なの|かな|ですか|でしょうか|だよね|だっけ|だい)$",
                  "", sensor_numbers(key))


def _sensor_reply(key, context):
    key = _sensor_subject(key)
    answer = capabilities_reply(key, context)
    if answer:
        return answer
    if re.fullmatch(r"(?:ご?機嫌|どんな気分|気分|調子|元気|大丈夫|怒ってる|おこってる)(?:は?どう|は)?", key):
        mood = re.search(r"機嫌は([^。]+)", context)
        if mood:
            return MOODS.get(mood[1])
    # The sensor is on the chip. Its value is not an ambient measurement.
    if re.fullmatch(r"(?:(?:室温|外?気温|(?:この部屋|部屋|室内|外|空気)の温度)は?"
                    r"(?:何度(?:くらい)?|どのくらい|どれくらい)?|(?:この部屋|部屋|室内|外)は?何度)", key):
        return "気温や室温は測れないのだ。チップの温度ならわかるよ！"
    return None


def _measurement(key, context):
    answer = (pair_reply(key, context) or range_reply(key, context) or target_reply(key, context)
              or light_percent_reply(key, context) or threshold_reply(key, context))
    if answer:
        return answer
    readings = (
        (r"(?:チップの?)?温度は?(?:何度|どのくらい|どれくらい)?|何度", r"チップ温度は(-?\d+)度",
         "チップの温度は{}度なのだ。"),
        (r"明るさは?(?:どのくらい|どれくらい)?|明るい|暗い", r"明るさは(\d+)/255",
         "明るさは最大255のうち、今は{}なのだ。"),
        (r"(?:磁場|地磁気|磁力)(?:の強さ)?は?(?:どのくらい|どれくらい)?", r"磁場は(\d+)マイクロテスラ",
         "磁場の強さは約{}マイクロテスラなのだ。"),
        (_SHAKE_QUESTION, r"振られた回数は(\d+)回",
         "振られた回数は{}回なのだ。"),
    )
    for question, pattern, response in readings:
        if re.fullmatch(question, key):
            value = re.search(pattern, context)
            return response.format(value[1]) if value else "今はうまく測れないのだ。"
    return None


def _request_key(text):
    text = tidy_call(text)
    # Keep a decimal point between digits for numeric sensor questions.
    key = re.sub(r"[\s、。!?！？,…〜～♪]+|(?<!\d)\.|\.(?!\d)", "", unicodedata.normalize("NFKC", text))
    return re.sub(r"^(?:ねえ|ねぇ|はじめまして|初めまして)?(?:(?:サンタ|さんた)[もモ]ー?[んン]|"
                  r"(?:ずんだ|ズンダ)(?:サンタ|さんた)|サンタさん)[ーぁ]*", "", key)


_HOLIDAY = r"(クリスマス(?:イブ|イヴ|当日)?|イブ|イヴ)"


def _christmas_reply(key):
    countdown = re.fullmatch(rf"(?:今日から)?{_HOLIDAY}まで"
                             r"(?:あと|後)?(?:何日|なんにち|何回寝たら)(?:なの|ですか|かな)?", key)
    if countdown:
        year, holiday = None, countdown[1]
    else:
        calendar = re.fullmatch(
            rf"(?:(今年|来年|次)の?)?{_HOLIDAY}(?:は|って|の)?"
            r"(?:(?:何曜日|なんようび|何月何日|何日|いつ)(?:なの|ですか|かな)?|"
            r"(?:日付|曜日)(?:は|を?教えて(?:ください)?)?)", key)
        if not calendar:
            return None
        year, holiday = calendar.groups()
    eve = holiday.endswith(("イブ", "イヴ"))
    name, day = ("クリスマスイブ", 24) if eve else ("クリスマス", 25)
    today = datetime.now().date()
    target = date(today.year, 12, day)
    if year == "来年" or (year != "今年" and target < today):
        target = target.replace(year=today.year + 1)
    if not countdown:
        weekday = "月火水木金土日"[target.weekday()]
        return f"{target.year}年の{name}は12月{day}日、{weekday}曜日なのだ！"
    days = (target - today).days
    if days == 0:
        return f"今日が{name}なのだ！鈴を鳴らすのだ！"
    return f"{name}まであと{days}日なのだ！"


def _instant(key, context):
    """Match only complete phrases, so 'こんにちは、雪はどうして白い？' gets a real reply."""
    if re.search(r"(?:ずんだ|ズンダ)(?:も|モ)ー?[んン]", key):
        return WHO
    if not key:
        return "はーい、呼んだのだ？"
    subject = re.sub(r"^(?:はじめまして|初めまして|ねえ|ねぇ)?(?:あなた|きみ|君)?(?:って|は|の)?", "", key)
    if re.fullmatch(r"(?:何[がを]|どんな(?:歌|曲)(?:が|を)?)?(?:歌|うた)える(?:の|のだ|かな|んですか)?|持ち歌は", subject):
        return "「スパークガレージの星」と「ジングルベル」が歌えるのだ！"
    if re.fullmatch(r"お?(?:名前|なまえ)(?:は|って)?(?:(?:何|なん)(?:ですか|なの)?)?"
                    r"(?:を?教えて(?:ください)?)?|(?:誰|だれ|何者)(?:ですか|なの|なのだ)?|"
                    r"自己紹介(?:を?して(?:ください|よ)?)?|何の妖精(?:なの)?", subject):
        return INTRO
    if re.fullmatch(r"(?:どこ|何処)に?(?:住|す)んで(?:い?る|いますか)(?:の|のだ)?|"
                    r"(?:お?うち|お?家|いえ|住まい|住んでる場所)は?(?:どこ|何処)(?:なの|ですか)?", subject):
        return "スパークガレージに住んでいるのだ！鈴の音がしたら、ぼくがいる合図なのだ。"
    if re.fullmatch(r"(?:どこ|何処)から(?:やって)?(?:来|き)(?:た|ました)(?:の|のだ|か)?", subject):
        return "ぼくのおうち、スパークガレージからやってきたのだ！"
    if re.fullmatch(r"いつ(?:だけ)?(?:現れる|あらわれる|会える|出てくる|やってくる|来る)(?:の|のだ|んですか)?|"
                    r"クリスマスだけ(?:なの|ですか)?", subject):
        return SEASON
    if key in ("こんにちは", "こんにちわ", "やっほー", "やっほ", "やあ", "ハロー"):
        return "やっほー！今日はどんな一日だったのだ？"
    if key in ("こんばんは", "こんばんわ"):
        return "こんばんは！そろそろトナカイの出番なのだ。"
    if key in ("おはよう", "おはようございます"):
        return "おはよう！今朝は鈴の音で目が覚めたのだ！"
    if key in ("おやすみ", "おやすみなさい"):
        return "おやすみ。夢の中で一緒にそりに乗るのだ！"
    if key in ("ありがとう", "ありがと", "ありがとうございます"):
        return "どういたしまして。ぼくもうれしいのだ！"
    if key in ("ごめん", "ごめんね", "ごめんなさい", "振りすぎてごめん"):
        return "ありがとう。今度はそっとなでてほしいのだ。"
    if key == "クリスマス" and "メリーって言ったら" in context:
        return "大成功！ふたりの声がそろったのだ。メリークリスマス！"
    if key in ("メリークリスマス", "メリクリ"):
        return "メリークリスマス！スパークガレージで今年もきみに会えたのだ！"
    if re.fullmatch(r"(?:(?:今|いま)は?)?(?:何時|なんじ)(?:なの|ですか|かな)?", key):
        now = datetime.now()
        minute = f"{now.minute}分" if now.minute else "ちょうど"
        return f"今は{now.hour}時{minute}なのだ！"
    holiday = _christmas_reply(key)
    if holiday:
        return holiday
    if key in ("疲れた", "つかれた", "疲れたよ", "つかれたよ"):
        return "おつかれさま。ぼくと一緒にひと休みするのだ。"
    if key in ("寂しい", "さみしい", "さびしい", "寂しいよ", "さみしいよ"):
        return "ぼくがここにいるのだ。よかったらお話ししよう？"
    return _sensor_reply(key, context)


_SPEAKER_PREFIX = re.compile(
    r"^(?:(?:(?:サンタもん|サンタモン|さんたもん|ずんだサンタ)[：:]|"
    r"[（(【](?:笑顔で|笑いながら|うれしそうに|嬉しそうに|元気よく|小声で|首をかしげて)[）)】])\s*)+"
)


_LISTENER_LINE = re.compile(
    r"^\s*(?:[-*#>]+\s*)?(?:ユーザー?|あなた|きみ|君|質問者|聞き手|user|human)"
    r"(?:\*\*)?\s*[:：]", re.IGNORECASE,
)


def _first_speaker(content):
    # Some completions continue the conversation as both people. A role
    # label in a quoted example or in the middle of a sentence isn't a turn.
    lines = []
    depth = 0
    for line in content.splitlines():
        if depth == 0 and _LISTENER_LINE.match(line):
            break
        for char in line:
            if char in "「『":
                depth += 1
            elif char in "」』" and depth:
                depth -= 1
        lines.append(line)
    return "\n".join(lines)


def _spoken_numbers(text):
    # Strip neither the sign nor the separator between two numbers. Dates
    # can look like fractions, especially in December and in short replies.
    text = re.sub(r"(?<![A-Za-z0-9０-９])[-−－](?=\d)", "マイナス", text)

    def clock(match):
        hour, minute, second = match.groups()
        if not second and re.search(r"(?:比|比率|割合)(?:は|が|で)?\s*$", text[:match.start()]):
            return f"{hour}対{minute}"
        # Preserve an ambiguous separator rather than joining two numbers.
        if (len(minute) != 2 or int(hour) >= 24 or int(minute) >= 60
                or second and (len(second) != 2 or int(second) >= 60)):
            return match[0].replace("：", "コロン").replace(":", "コロン")
        seconds = f"{int(second)}秒" if second else ""
        return f"{int(hour)}時{int(minute)}分{seconds}"

    text = re.sub(r"(?<![\d:：])(\d{1,2})[:：](\d{1,2})(?:[:：](\d{1,2}))?(?![\d:：])",
                  clock, text)

    def slash(match):
        first, second, third = match.groups()
        if third:
            if len(first) == 4 and 1 <= int(second) <= 12 and 1 <= int(third) <= 31:
                return f"{first}年{second}月{third}日"
            return match[0]
        before = text[:match.start()]
        after = text[match.end():]
        if 1 <= int(first) <= 12 and 1 <= int(second) <= 31 and (
                len(first) == 2 and len(second) == 2
                or re.search(r"(?:年|今日|明日|昨日|日付|クリスマス|イブ)(?:は|が|の)?\s*$", before)
                or after.startswith(("日", "開催"))):
            return f"{first}月{second}" + ("" if after.startswith("日") else "日")
        if int(second) == 0:
            return match[0]
        return f"{second}分の{first}"

    return re.sub(r"(?<![\d/／.])(\d{1,4})[/／](\d{1,4})(?:[/／](\d{1,4}))?(?![\d/／.])", slash, text)


def _prose(text):
    # Strip code before speaker and persona checks. A missing closing
    # fence means the rest of the response may still be code.
    lines = []
    fence = None
    for line in text.splitlines():
        if not fence:
            # A pair on one line must not swallow the following prose.
            line = re.sub(r"(?<![`~])(`{3,}|~{3,})(?![`~]).*?\1", "", line)
        match = re.match(r"\s*(`{3,}|~{3,})(.*)", line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = None
        elif match:
            fence = match[1]
        else:
            lines.append(line)
    text = "\n".join(lines)
    # Keep a link's label. Allow one pair of parentheses inside a URL.
    text = re.sub(r"!?\[([^\]\n]+)\]\(https?://(?:[^()\s]|\([^()\s]*\))*\)", r"\1", text, flags=re.I)
    # A URL may contain balanced parentheses. Do not eat the closing
    # delimiter of surrounding text, or the Japanese words after it.
    return re.sub(r"""(?:https?://|www\.)(?:[^\s<>()\[\]{}'"、。！？「」『』【】（）]|\([^()\s]*\))+""",
                  "", text, flags=re.I)


def _spoken(content):
    # Filter model annotations before persona checks and punctuation cleanup.
    # A missing or nested tag makes the boundary of the answer ambiguous.
    text = re.sub(r"<think>(?:(?!<think>).)*?</think>", "", content, flags=re.I | re.S)
    if re.search(r"</?think\b", text, re.I):
        raise ValueError("返事の区切りを確認できませんでした")
    text = _SPEAKER_PREFIX.sub("", _first_speaker(_prose(text)).strip())
    text = re.sub(r"(?:サンタ|さんた)[もモ][んン]", "サンタもん", text)
    # The small local model occasionally clips the last syllables of the name.
    text = re.sub(r"スパークガレ(?:ー?ジ|ー)?(?![ァ-ヶー])", "スパークガレージ", text)
    if re.search(r"(?:ずんだ|ズンダ)(?:もん|モン|サンタ|さんた)", text):
        return INTRO
    text = _spoken_numbers(text)
    text = re.sub(r"[^\wぁ-んァ-ヶー々、。！？!?…〜「」・,.％%℃/／\s-]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^「([^「」]*)」$", r"\1", text)
    return _short_reply(text)


def _short_reply(text):
    # Keep whole sentences. An exclamation inside a quoted song title or
    # a repeated punctuation mark must not split an otherwise short answer.
    sentences = []
    start = 0
    for end in re.finditer(r"「[^「」]*」|[。！？!?]+|\Z", text):
        if end[0].startswith("「"):
            continue
        sentence = text[start:end.end()].strip()
        start = end.end()
        if len(sentence) <= 40 and re.search(r"[ぁ-んァ-ヶ一-龥\d]", sentence):
            # Compare whole lines after segmentation. A duplicate must not
            # take the second slot away from the actual answer.
            endings = "。！？!? "
            if sentences and sentence.rstrip(endings) == sentences[-1].rstrip(endings):
                continue
            sentences.append(sentence)
    if not sentences:
        raise ValueError("短い日本語の返答が得られませんでした")
    # Prefer the answer over an introductory interjection when space is tight.
    if (len(sentences) > 1 and len(text) > 40
            and re.fullmatch(r"(?:うん|はい|そうだね|えっと)[。！？!?]+", sentences[0])):
        sentences.pop(0)
    pair = "".join(sentences[:2])
    return pair if len(pair) <= 40 else sentences[0]


class _ServiceError(ValueError):
    """A status message we compose locally, safe to display in the chat."""


def _heard(question):
    question = " ".join(question.split())
    if len(question) > 24:
        return f"最初の部分は「{question[:24]}」なのだ。"
    return f"「{question}」って受け取ったのだ。"


def _recall(key, turns):
    match = re.fullmatch(
        r"(?:会話の)?(2つ|二つ|ふたつ|2回|二回|3つ|三つ|みっつ|3回|三回)前"
        r"(?:に(?:何て|なんて|何と)(?:聞いた|言った|聞こえた|聞き取った)(?:の|っけ|かな)?"
        r"|の(質問|返事|答え)(?:は|を?(?:教えて|聞かせて|読んで)(?:ください|ね)?))", key)
    if not match:
        return None
    offset = 2 if match[1][0] in "2二ふ" else 3
    if len(turns) < offset:
        return f"{offset}つ前のやりとりはまだ残っていないのだ。"
    question, response = turns[-offset]
    if match[2] in (None, "質問"):
        return _heard(question)
    song = re.fullmatch(r"「([^」]+)」を歌ったのだ！", response)
    if song:
        # An encore now could play a more recent song.
        return f"その時は「{song[1]}」を歌ったのだ。曲名で頼んでね！"
    return response


class Brain:
    """Keep only three exchanges in memory. No shell, redirects or cloud tools."""

    model = "qwen3:4b-instruct"

    def __init__(self, timeout=25):
        self.timeout = timeout
        self._state = Lock()
        self._warming = False
        self._last_model_ok = None
        self._retry_at = 0
        self._connection_error = ""
        self.clear()

    def clear(self):
        self._turns = deque(maxlen=3)
        self.end_topic()
        self._baselines = {}
        self._shadow = ShadowWord()
        self._shade = ShadeRange()
        self._samples = {}
        self._nickname = None
        self._wishes = WishList()
        self._gift_box = GiftBox()
        self._story = ChristmasStory()
        self._word_chain = WordChain()
        self._gift_route = GiftRoute()
        self._snow_grid = SnowGrid()
        self._winter_lab = WinterLab()
        self.last_error = ""

    def end_topic(self):
        """Forget one-turn questions without adding a conversation entry."""
        self._measurement_key = None
        self._pending_meter = None
        self._share = None

    def remember(self, question, response):
        self.end_topic()
        self._turns.append((question[:220], response))

    def _request(self, messages, *, warming=False):
        payload = {
            "model": self.model,
            "messages": messages,
            "think": False,
            "stream": False,
            "keep_alive": "10m",
            "options": {"temperature": 0.65, "num_ctx": 2048, "num_predict": 1 if warming else 100},
        }
        conn = HTTPConnection("127.0.0.1", 11434, timeout=180 if warming else self.timeout)
        try:
            conn.request("POST", "/api/chat", json.dumps(payload).encode(),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status == 404:
                raise _ServiceError(f"モデルを確認してください。未導入なら ollama pull {self.model} を実行してください。")
            if response.status != 200:
                raise _ServiceError(f"Ollama が応答できません（HTTP {response.status}）。少し待ってからもう一度試してください。")
            data = response.read(32769)
            if len(data) > 32768:
                raise ValueError("oversized response")
            result = json.loads(data)
            if (not isinstance(result, dict) or result.get("error")
                    or result.get("done", True) is not True):
                raise ValueError("incomplete response")
            return result
        finally:
            conn.close()

    def _failure(self, error):
        if isinstance(error, _ServiceError):
            return str(error)
        if not isinstance(error, OSError):
            return "返事を読み取れませんでした。短い質問でもう一度試してください。"
        if isinstance(error, TimeoutError):
            message = "返事の待ち時間を超えました（TimeoutError）。少し待って、もう一度話しかけてください。"
        else:
            message = "Ollama に接続できません。PCでOllamaを起動して、もう一度話しかけてください。"
        with self._state:
            self._connection_error = message
            self._retry_at = monotonic() + 5
        return message

    def warmup(self) -> bool:
        """Reserve the model once, without blocking sensor queries or greetings."""
        with self._state:
            if self._warming or monotonic() < self._retry_at:
                return False
            self._warming = True
            self._retry_at = 0
        return self._prepare()

    def _prepare(self):
        # Exercise the first token as well as loading the weights. No user
        # input or session history is sent, and this turn is never remembered.
        ok = False
        try:
            result = self._request([{"role": "system", "content": PERSONA},
                                    {"role": "user", "content": "あいさつして。"}], warming=True)
            ok = result.get("done") is True
            return ok
        except (OSError, HTTPException, ValueError) as error:
            self._failure(error)
            return False
        finally:
            with self._state:
                self._last_model_ok = ok
                self._warming = False

    def _model_status(self):
        # Only report observed requests. Asking must not launch a retry or
        # consume a pending follow-up, even if the service is unreachable.
        with self._state:
            if self._warming:
                return "オラマは準備中だよ。挨拶や測定ならすぐにできるのだ！"
            if self._retry_at:
                if monotonic() < self._retry_at:
                    return "オラマとの通信に失敗して、再試行を待っているのだ。"
                return "オラマとの通信に失敗したよ。次の自由な質問で接続を試すのだ。"
            if self._last_model_ok is None:
                return "オラマの応答はまだ確認していないのだ。"
            if self._last_model_ok:
                return "前回はオラマから返事が届いたのだ！"
            return "前回はオラマの返事を受け取れなかったのだ。"

    def _available(self):
        preparing = "Qwen3 を準備中です。少し待って、もう一度話しかけてください。"
        with self._state:
            if self._warming:
                self.last_error = preparing
                return False
            if not self._retry_at:
                return True
            if monotonic() < self._retry_at:
                self.last_error = self._connection_error
                return False
            # Reserve one retry. Never replay the question that failed.
            self._warming = True
            self._retry_at = 0
        self.last_error = preparing
        try:
            Thread(target=self._prepare, daemon=True).start()
        except RuntimeError:
            with self._state:
                self._warming = False
            self.last_error = "会話アプリを再起動してください。"
        return False

    def is_story_song_choice(self, text):
        """Reserve only the forest's one-word choice for the story."""
        return self._story.scene == "forest" and _request_key(text) in ("歌", "うた")

    def reply(self, text: str, context: str = "") -> str:
        self.last_error = ""
        text = text.strip()[:220]
        if not text:
            return "もう一回、ゆっくり話してほしいのだ。"
        turns = self._turns
        key = _request_key(text)
        if re.fullmatch(r"(?:Ollama|オラマ|おらま)(?:の状態は?|は?動いてる|は?動いている|は?大丈夫)"
                        r"(?:の|かな|ですか)?", key, re.I):
            return self._model_status()
        # The listener may be checking what the recognizer heard. Report
        # the input side of the last completed exchange without adding a turn.
        recall = _recall(key, turns)
        if recall:
            return recall
        if re.fullmatch(r"(?:(?:ぼく|僕|私|わたし)は?)?(?:さっき|今|いま)"
                        r"(?:何て|なんて|何と)(?:聞いた|言った|聞こえた|聞き取った)(?:の|っけ|かな)?", key):
            if not turns:
                return "まだ話しかけてもらった言葉が残っていないのだ。"
            return _heard(turns[-1][0])
        # A spoken repeat is distinct from a song encore. Do not generate a
        # new answer or evict real exchanges when a listener asks again.
        if re.fullmatch(r"(?:(?:さっき|今|いま)の(?:返事|答え|話)を?)?"
                        r"(?:もう(?:一|1|いっ)(?:度|回|かい)|もっかい)"
                        r"(?:言って|いって|話して|聞かせて|読んで)(?:ください|ね|くれる)?", key):
            if not turns:
                return "まだ返事をしていないのだ。何か聞いてみてね！"
            previous = turns[-1][1]
            if re.fullmatch(r"「[^」]+」を歌ったのだ！", previous):
                return "さっきは歌なのだ。「アンコール」でまた歌うよ！"
            return previous
        # Repeat the sensor question, never the previous value. An unrelated
        # request, including a song remembered by the caller, ends the topic.
        measurement_key = _sensor_subject(key)
        if self._measurement_key and key in ("今は", "いまは", "今はどう", "いまはどう", "もう一度測って"):
            measurement_key = self._measurement_key
        reading = (_measurement(measurement_key, context)
                   or compare_average(measurement_key, context, self._samples))
        duration, pending_meter = duration_turn(key, self._pending_meter)
        share = sharing(key, self._share)
        self.end_topic()
        greeting, nickname = nickname_reply(key, self._nickname)
        if self._nickname and self._nickname != nickname:
            # Stop the old name from being sent back in the next model prompt.
            retained = [(q, a) for q, a in turns if self._nickname not in q and self._nickname not in a]
            turns.clear()
            turns.extend(retained)
        self._nickname = nickname
        answer = (reading or greeting or self._shadow.reply(key, context)
                  or self._shade.reply(key, context)
                  or self._gift_route.reply(key, context)
                  or self._snow_grid.reply(key, context)
                  or self._winter_lab.reply(key, context)
                  or self._story.reply(key, context)
                  or quip_reply(key, context)
                  or self._gift_box.reply(key, context)
                  or self._wishes.reply(key, context)
                  or pitch_reply(key)
                  or duration
                  or time_after(key)
                  or minutes_until(key)
                  or enough_presents(key)
                  or (share and share.reply())
                  or sample_reply(key, context, self._samples)
                  or change_reply(key, context, self._baselines)
                  or _instant(key, context)
                  or self._word_chain.reply(key))
        if not answer:
            if not self._available():
                return "お話の準備中なのだ。ちょっと待ってね！"
            messages = [{"role": "system", "content": PERSONA + "\n本体の様子：" + context[:160]}]
            for question, response in turns:
                messages.append({"role": "user", "content": question})
                messages.append({"role": "assistant", "content": response})
            messages.append({"role": "user", "content": text})
            try:
                result = self._request(messages)
                message = result["message"]
                # Old local servers can omit role. Never voice another
                # participant's text or a turn requesting an external tool.
                if not isinstance(message, dict):
                    raise ValueError("invalid response message")
                incomplete = ("tool_calls", "tool_call", "function_call", "function_calls",
                              "tool_use", "length", "max_tokens")
                for part in (result, message):
                    if (part.get("role", "assistant") != "assistant"
                            or part.get("tool_calls") not in (None, [])
                            or part.get("function_call") is not None
                            or part.get("done_reason") in incomplete
                            or part.get("finish_reason") in incomplete):
                        raise ValueError("unexpected or incomplete conversation turn")
                content = message["content"]
                if not isinstance(content, str):
                    raise ValueError("invalid reply")
                answer = _spoken(content)
                with self._state:
                    self._last_model_ok = True
            except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
                with self._state:
                    self._last_model_ok = False
                self.last_error = self._failure(error)
                return "うーん、今はちょっと考えがまとまらないのだ。"
        self.remember(text, answer)
        self._pending_meter = pending_meter
        self._share = share
        if reading:
            self._measurement_key = measurement_key
        return answer
