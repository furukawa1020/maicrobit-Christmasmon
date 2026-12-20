"""クリスマスの短いやりとり。状態は会話ごとにメモリだけで保持する。"""

from datetime import datetime
import random
import re
from typing import NamedTuple

from sensor_talk import light_level, magnetic_field, shake_count


_LIST = r"(?:(?:欲しい|ほしい)(?:物|もの)|プレゼント)(?:の)?リスト"
_ADD = r"(?:追加して|入れて|書いて)"
_REMOVE = r"(?:消して|外して|削除して)"
_SLOT = r"([0-9]{1,2}|[一二三四五六七八九])番(?:目)?"
_WISH_NAME = re.compile(r"[ぁ-んァ-ヶー一-龥々A-Za-z0-9・]{1,8}")


class GiftBox:
    """Use the board's own shake counter to unlock a surprise."""

    def __init__(self):
        self.start = None

    def reply(self, key, context):
        if key in ("プレゼントの箱を開けたい", "プレゼントの箱をあけたい", "プレゼントの箱ゲーム"):
            self.start = shake_count(context)
            if self.start is None:
                return "本体をつないでから「プレゼントの箱を開けたい」と言ってね！"
            self.target = random.randint(1, 3)
            return f"本体をちょうど{self.target}回振って、「箱を開けて」と言ってね！"
        if key in ("箱を開けて", "箱をあけて", "プレゼントの箱を開けて"):
            if self.start is None:
                return "先に「プレゼントの箱を開けたい」と言ってね！"
            current = shake_count(context)
            if current is None or current < self.start:
                self.start = None
                return "回数がわからなくなったのだ。最初から挑戦してね！"
            left = self.target - (current - self.start)
            if left > 0:
                return f"あと{left}回振って「箱を開けて」と言ってね！"
            self.start = None
            if left < 0:
                return f"{-left}回多かったのだ！また箱に挑戦してね。"
            gift = random.choice(("そりの形のクッキー", "星のかけら", "光るトナカイの角"))
            return f"ぴったり！箱の中身は{gift}なのだ！"


class WishList:
    def __init__(self):
        self.items = []
        self.previous = None
        self.shake_start = None

    def reply(self, key, context=""):
        if key in ("プレゼントを振って選ぶ", "振ってプレゼントを選ぶ", "プレゼントを振って選びたい"):
            if len(self.items) < 2:
                return "欲しいものリストに二つ以上入れてね！"
            self.shake_start = shake_count(context)
            if self.shake_start is None:
                return "振った回数がわからないのだ。本体をつないでね！"
            return f"1回で{self.items[0]}、2回で{self.items[1]}。順に回るよ。振って「プレゼントを決めて」と言ってね！"
        if key in ("プレゼントを決めて", "プレゼントをきめて"):
            current = shake_count(context)
            if self.shake_start is None:
                return "先に「プレゼントを振って選ぶ」と言ってね！"
            if current is None or current < self.shake_start:
                self.shake_start = None
                return "回数がわからなくなったのだ。もう一度選び直してね！"
            count = current - self.shake_start
            if not count:
                return "まだ振ってないよ。1回以上振ってね！"
            self.shake_start = None
            index = (count - 1) % len(self.items)
            return f"{count}回振ったから、{index+1}番の{self.items[index]}に決定なのだ！"
        if re.fullmatch(rf"{_LIST}の(?:最後の|直前の)?変更を?(?:取り消して|元に戻して)(?:ね|ください)?", key):
            if self.previous is None:
                return "取り消せる変更はまだないのだ。"
            self.items, self.previous = self.previous, None
            self.shake_start = None
            return "一つ戻したよ！" + wish_reply("欲しいものリスト", self.items)
        before = self.items.copy()
        result = wish_reply(key, self.items)
        if before != self.items:
            self.previous = before
            self.shake_start = None
        return result


def wish_reply(key, wishes):
    if re.fullmatch(rf"{_LIST}(?:は|を?(?:教えて|見せて|読んで|読み上げて))?", key):
        if not wishes:
            return "空っぽなのだ。「欲しいものリストに本を追加して」と言ってね！"
        return "欲しいものは" + "、".join(wishes) + "なのだ！"
    if re.fullmatch(rf"{_LIST}を?(?:全部)?(?:消して|空にして|リセットして)", key):
        wishes.clear()
        return "欲しいものリストを空にしたのだ。"
    swap = re.fullmatch(
        rf"{_LIST}の?{_SLOT}と{_SLOT}を(?:入れ替えて|いれかえて|交換して)(?:ください|ね)?", key)
    if swap:
        first, second = map(_count, swap.groups())
        for position in (first, second):
            if not 1 <= position <= len(wishes):
                return f"{position}番目にはまだ何も入っていないのだ。"
        if first == second:
            return "同じ番号なのだ。違う番号を二つ教えてね！"
        i, j = first - 1, second - 1
        wishes[i], wishes[j] = wishes[j], wishes[i]
        return f"入れ替えたよ！{first}番は{wishes[i]}、{second}番は{wishes[j]}なのだ。"
    slot = re.fullmatch(
        rf"{_LIST}の?{_SLOT}"
        r"(?:(?:は|は何|を教えて)|を(.+?)に(?:変えて|替えて|して|変更して)(?:ください|ね)?"
        rf"|を({_REMOVE})(?:ください|ね)?)", key)
    if slot:
        position = _count(slot[1])
        if not 1 <= position <= len(wishes):
            return f"{position}番目にはまだ何も入っていないのだ。"
        if slot[3]:
            removed = wishes.pop(position - 1)
            return f"{position}番目の{removed}を外したのだ。"
        item = slot[2]
        if not item:
            return f"{position}番目は{wishes[position-1]}なのだ！"
        if not _WISH_NAME.fullmatch(item):
            return "プレゼントの名前を8文字以内で教えてね。"
        if item in wishes:
            return f"{item}はもうリストにあるのだ。"
        wishes[position-1] = item
        return f"{position}番目を{item}に変えたのだ！"
    # Require a complete list command. Never infer a wish from general chat.
    for adding, particle, action in ((True, "に", _ADD), (False, "から", _REMOVE)):
        match = (re.fullmatch(rf"{_LIST}{particle}(.+?)を{action}(?:ください|ね)?", key)
                 or re.fullmatch(rf"(.+?)を{_LIST}{particle}{action}(?:ください|ね)?", key))
        if not match:
            continue
        item = match[1]
        if not _WISH_NAME.fullmatch(item):
            return "プレゼントの名前を8文字以内で教えてね。"
        if not adding:
            if item not in wishes:
                return f"リストに{item}は入っていないのだ。"
            wishes.remove(item)
            return f"{item}をリストから外したのだ。"
        if item in wishes:
            return f"{item}はもうリストにあるのだ。"
        if len(wishes) >= 3:
            return "リストは3つまでなのだ。どれか外す？"
        wishes.append(item)
        return f"{item}をリストに入れたのだ！"
    return None


class ChristmasStory:
    """One opening, two paths and four endings. Unrelated questions can interrupt."""

    scenes = {
        "start": ("スパークガレージの星が消えたのだ！森と屋根、どっちを探す？",
                  ((r"(?:森|もり)", "forest"), (r"(?:屋根|やね)", "roof"))),
        "forest": ("森の奥で星が迷子なのだ。鈴と歌、どっちで呼ぶ？",
                   ((r"(?:鈴|すず)(?:を鳴らす)?", "bell"), (r"(?:歌|うた)(?:を歌う)?", "song"))),
        "roof": ("屋根の先に星が引っかかったのだ！そりとはしご、どっちで助ける？",
                 ((r"(?:そり|ソリ|橇)", "sleigh"), (r"(?:はしご|ハシゴ|梯子)", "ladder"))),
    }
    endings = {
        "bell": "ちりん！鈴の音を追って、星がぼくの帽子に帰ってきたのだ。",
        "song": "きみの歌に星がハモったのだ！森じゅうの木がツリーになったよ。",
        "sleigh": "そりで星をすくったのだ！そのまま天の川までひとっ飛び！",
        "ladder": "きみがはしごを支えて、ぼくが星を取ったのだ！ツリーに飾ろう。",
    }

    def __init__(self):
        self.scene = None
        self.history = []
        self.shake_start = self.field_start = None

    def reply(self, key, context=""):
        if re.fullmatch(r"(?:(?:クリスマス|サンタもん)の|選べる)(?:物語|お話|おはなし)"
                        r"(?:を?(?:聞かせて|きかせて|始めて|して|読んで)(?:ください|ね)?)?", key):
            self.history.clear()
            self.scene = "start"
            self.shake_start = self.field_start = None
            return self.scenes[self.scene][0]
        if not self.scene and not self.history:
            return None
        if re.fullmatch(r"(?:物語|お話|おはなし)(?:は|を)?(?:やめて|おしまい|終わり|中止して)", key):
            self.scene = None
            self.history.clear()
            self.shake_start = self.field_start = None
            return "お話はここまでなのだ。また遊ぼうね！"
        if re.fullmatch(r"(?:物語|お話|おはなし)(?:を|の)?(?:(?:一|1|ひと)つ(?:前に)?|前の場面に)"
                        r"(?:戻して|戻って)(?:ください|ね)?", key):
            if self.history:
                self.scene = self.history.pop()
            self.shake_start = self.field_start = None
            return self.scenes[self.scene][0]
        # A completed story can be rewound explicitly, but should no
        # longer consume words like 森 or a number from another game.
        if not self.scene:
            return None
        prompt, choices = self.scenes[self.scene]
        if key in ("お話の続き", "物語の続き", "どっちだっけ", "選択肢を教えて"):
            return prompt
        if key in ("明るさでどう選ぶ", "明るさで選ぶ方法を教えて"):
            return "暗いと一番、明るいと二番。「明るさで選んで」と言ってね！"
        if key in ("磁場で選ぶ", "磁場で選びたい", "磁力で選ぶ"):
            self.shake_start = None
            self.field_start = magnetic_field(context)
            if self.field_start is None:
                return "磁場が測れないのだ。一番か二番で教えてね！"
            return "磁場の変化が20マイクロテスラ以上なら二番、ほかは一番。「決めて」と言ってね！"
        if self.field_start is not None and key in ("決めて", "きめて", "磁場で決めて"):
            field = magnetic_field(context)
            if field is None:
                self.field_start = None
                return "磁場がわからないのだ。「磁場で選ぶ」からやり直してね。"
            key = "二番" if abs(field - self.field_start) >= 20 else "一番"
        if key in ("振って選ぶ", "振って選びたい", "振った回数で選ぶ"):
            self.field_start = None
            self.shake_start = shake_count(context)
            if self.shake_start is None:
                return "回数がわからないのだ。一番か二番で教えてね！"
            return "一番なら1回、二番なら2回振って「決めて」と言ってね！"
        if self.shake_start is not None and key in ("決めて", "きめて", "振った回数で決めて"):
            count = shake_count(context)
            start, self.shake_start = self.shake_start, None
            if count is None:
                return "回数がわからないのだ。一番か二番で教えてね！"
            if count == start:
                self.shake_start = start
                return "まだ増えていないのだ。振ってから「決めて」と言ってね！"
            if count - start not in (1, 2):
                return "回数が合わないのだ。「振って選ぶ」からやり直してね！"
            key = "一番" if count - start == 1 else "二番"
        if key in ("明るさで選んで", "光で選んで", "明るさで決めて"):
            light = light_level(context)
            if light is None:
                return "明るさがわからないのだ。一番か二番で教えてね！"
            key = "一番" if light < 128 else "二番"
        for index, (word, target) in enumerate(choices):
            if (key in (("1番", "一番"), ("2番", "二番"))[index]
                    or re.fullmatch(word + r"(?:で|にする|へ行く|に行く|を探す|を使う|がいい|だよ)?", key)):
                self.history.append(self.scene)
                self.shake_start = self.field_start = None
                if target in self.endings:
                    self.scene = None
                    return self.endings[target]
                self.scene = target
                return self.scenes[target][0]
        return None


_NUMBER = r"(?:[0-9]{1,4}|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九零〇])"
_PRESENT = r"(?:お菓子|おかし|あめ玉|飴玉|アメ|あめ|飴|クッキー|チョコ(?:レート)?|ケーキ|プレゼント|りんご|リンゴ)"


def _count(word):
    if word.isdecimal():
        return int(word)
    digits = "〇一二三四五六七八九"
    if "十" in word:
        tens, ones = word.split("十")
        return 10 * digits.index(tens or "一") + digits.index(ones or "〇")
    return 0 if word == "零" else digits.index(word)


class Share(NamedTuple):
    count: int
    unit: str
    people: int

    def reply(self):
        if self.people == 0:
            return "0人には分けられないのだ。何人に配る？"
        share, left = divmod(self.count, self.people)
        remainder = f"{left}{self.unit}余るのだ。" if left else "ぴったり分けられたのだ！"
        return f"ひとり{share}{self.unit}ずつ。{remainder}"


def enough_presents(key):
    portions = re.fullmatch(
        rf"(?:{_PRESENT}[はが]?)?({_NUMBER})(個|枚|本|袋|箱|つ)(?:の{_PRESENT})?(?:で|を|なら)?"
        rf"(?:1人|一人|ひとり)(?:に|あたり)?({_NUMBER})(個|枚|本|袋|箱|つ)ずつ"
        r"(?:配ると|なら|で)?(?:何人に配れる|何人分|何人まで配れる)(?:の|かな|ですか)?", key)
    if portions:
        stock, unit, amount, portion_unit = portions.groups()
        unit = "個" if unit == "つ" else unit
        if unit != ("個" if portion_unit == "つ" else portion_unit):
            return "手持ちと一人分は同じ単位で教えてね！"
        size = _count(amount)
        if not size:
            return "一人分は1以上で教えてね！"
        people, extra = divmod(_count(stock), size)
        result = f"{extra}{unit}余るのだ。" if extra else "ぴったりなのだ！"
        return f"一人{size}{unit}ずつなら{people}人分だよ。{result}"
    packs = re.fullmatch(
        rf"(?:{_PRESENT}は?)?(?:1|一)袋(?:に)?({_NUMBER})(個|枚|本)(?:入り)?(?:で|なら)?"
        rf"({_NUMBER})人に(?:一人|1人|ひとり)?({_NUMBER})(個|枚|本)ずつ"
        r"(?:配るには|配るなら|だと|で)何袋(?:いる|必要|あれば足りる)?(?:かな|ですか)?", key)
    if packs:
        package, unit, people, amount, per_person = packs.groups()
        if unit != per_person:
            return "袋の中身と一人分は同じ単位で教えてね！"
        size = _count(package)
        total = _count(people) * _count(amount)
        if not size or not total:
            return "入り数も人数も一人分も1以上で教えてね！"
        bags = (total + size - 1) // size
        extra = bags * size - total
        result = f"{extra}{unit}余るのだ。" if extra else "ぴったりなのだ！"
        return f"{total}{unit}配るなら{bags}袋だよ。{result}"
    match = re.fullmatch(
        rf"(?:{_PRESENT}[はが]?)?({_NUMBER})(個|枚|本|袋|箱|つ)(?:の{_PRESENT})?"
        rf"(?:で|を|あるけど|あれば)?({_NUMBER})人に(?:一人|1人|ひとり)?"
        rf"({_NUMBER})(個|枚|本|袋|箱|つ)ずつ(?:配って|配ると|配るのに|で)?"
        r"(?:足りる|足りますか|何(個|枚|本|袋|箱)足りない)(?:かな|の)?", key)
    if not match:
        return None
    stock, unit, people, each, each_unit, asked = match.groups()
    unit = "個" if unit == "つ" else unit
    if unit != ("個" if each_unit == "つ" else each_unit) or (asked and asked != unit):
        return "手持ちと一人分は同じ単位で教えてね！"
    people, each = _count(people), _count(each)
    if not people or not each:
        return "人数と一人分は1以上で教えてね！"
    needed = people * each
    left = _count(stock) - needed
    if left == 0:
        return f"{needed}{unit}でぴったり足りるのだ！"
    if left < 0:
        return f"{needed}{unit}必要だよ。あと{-left}{unit}足りないのだ。"
    return f"{needed}{unit}あれば足りるよ。{left}{unit}余るのだ！"


def sharing(key, previous=None):
    if previous:
        change = re.fullmatch(rf"(?:じゃあ|では|それなら)?({_NUMBER})(人|個|枚|本|袋|箱|つ)"
                              r"(?:なら|だったら|の場合は|では|だと|にしたら)", key)
        if change:
            number, unit = change.groups()
            if unit == "人":
                return previous._replace(people=_count(number))
            if unit == previous.unit or (unit == "つ" and previous.unit == "個"):
                return previous._replace(count=_count(number))
    # Only answer questions about distributing whole items equally.
    match = re.fullmatch(
        rf"(?:{_PRESENT}[をがは]?)?({_NUMBER})(個|枚|本|袋|箱|つ)(?:の{_PRESENT})?(?:を|は)?"
        rf"({_NUMBER})人(?:で|に)(?:平等に|同じ数ずつ|均等に)?"
        r"(?:(?:分け|わけ)(?:ると|たら|るなら|て)|(?:配|くば)(?:ると|ったら|るなら|って))"
        r"(?:(?:(?:一|1)人|ひとり)(?:あたり)?何(?:個|枚|本|袋|箱|つ)(?:ずつ)?)?(?:かな|ですか|になる)?", key)
    if not match:
        return None
    count, unit, people = match.groups()
    return Share(_count(count), "個" if unit == "つ" else unit, _count(people))


_GREETING = {
    "こんにちは": "こんにちは", "こんばんは": "こんばんは", "おはよう": "おはよう",
    "おはようございます": "おはよう", "メリークリスマス": "メリークリスマス",
}


def nickname_reply(key, nickname):
    """Return the local answer and the requested name. Never infer it from introductions."""
    if key in ("呼び名を忘れて", "あだ名を忘れて", "私の名前を忘れて", "ぼくの名前を忘れて"):
        return "呼び名を忘れたのだ。", None
    if re.fullmatch(r"(?:(?:ぼく|僕|私|わたし)の)?(?:あだ名|呼び名)(?:は|は何|を教えて)", key):
        if not nickname:
            return "好きな呼び名のあとに「って呼んで」と言ってね！", None
        return f"{nickname}って呼んでいるのだ！", nickname
    if nickname and key in _GREETING:
        return f"{_GREETING[key]}、{nickname}！会えてうれしいのだ。", nickname
    match = re.fullmatch(
        r"(?:これから)?((?:ぼく|僕|私|わたし)(?:のこと)?(?:を|は))?"
        r"(.+?)(って|と)呼んで(?:ください|ね)?", key)
    if not match or (not match[1] and match[3] == "と"):
        return None, nickname
    name = match[2]
    if not re.fullmatch(r"[ぁ-んァ-ヶー一-龥々A-Za-z0-9]{1,8}", name):
        return "呼び名は8文字以内で教えてね。", nickname
    return f"わかったのだ。これからは{name}って呼ぶね！", name


def time_after(key):
    match = re.fullmatch(
        rf"(?:(?:今|いま)から)?(?:({_NUMBER})時間)?(?:(半)|({_NUMBER})分)?"
        r"(?:後|あと)(?:は|って)?(?:何時|なんじ)(?:何分)?(?:ですか|かな|になる)?", key)
    if not match:
        return None
    hours, half, minutes = match.groups()
    if not hours and not minutes:
        return None
    now = datetime.now()
    total = (now.hour + _count(hours or "0")) * 60 + now.minute
    total += 30 if half else _count(minutes or "0")
    days, clock = divmod(total, 24 * 60)
    hour, minute = divmod(clock, 60)
    day = ("", "明日の", "あさっての")[days] if days < 3 else f"{days}日後の"
    minutes_text = f"{minute}分" if minute else "ちょうど"
    return f"{day}{hour}時{minutes_text}なのだ！"


def minutes_until(key):
    match = re.fullmatch(
        rf"(?:(今日|明日)の?)?(午前|午後)?({_NUMBER})"
        rf"(?:時(?:(半)|({_NUMBER})分)?|:([0-9]{{1,2}}))まで"
        r"(?:あと|後)?(?:何分|なんぷん)(?:ですか|かな|ある)?", key)
    if not match:
        return None
    day, period, hour, half, minutes, clock_minutes = match.groups()
    hour = _count(hour)
    minute = 30 if half else _count(minutes or clock_minutes or "0")
    if minute >= 60 or (period and hour > 12) or hour > 24 or (hour == 24 and minute):
        return "時刻を確かめてね。「午後3時半まであと何分？」と聞いてね！"
    if period:
        hour = hour % 12 + (12 if period == "午後" else 0)
    now = datetime.now()
    remaining = hour * 60 + minute - (now.hour * 60 + now.minute)
    if day == "今日" and remaining < 0:
        return "今日のその時刻はもう過ぎたのだ！"
    if day == "明日" or remaining < 0:
        remaining += 24 * 60
        return f"明日のその時刻まであと{remaining}分なのだ！"
    if not remaining:
        return "今がちょうどその時刻なのだ！"
    return f"あと{remaining}分なのだ！"


# Only short answers to a question the board just asked belong here.
# "あるよ" alone means something different for a chimney and a present.
_QUIP_REPLIES = {
    "お星さま、取ってくれる？": (
        {"うん", "はい", "いいよ", "取るよ", "取ってあげる"}, "ありがとう！ツリーのてっぺんに飾るのだ。",
        {"いや", "いいえ", "無理", "むり", "取れない"}, "じゃあ紙で一緒に星を作ろうよ！"),
    "ここ、えんとつある？": (
        {"うん", "はい", "ある", "あるよ"}, "じゃあ帰りはえんとつからだ！すすで真っ黒になるかも。",
        {"ない", "ないよ", "いいえ", "ううん"}, "やっぱりドアで大正解だったのだ！"),
    "ぼくが出てきたらうれしい？": (
        {"うん", "はい", "嬉しい", "うれしい", "もちろん"}, "やったあ！リボンはぼくの帽子につけるのだ。",
        {"いや", "いいえ", "ううん", "うれしくない", "嬉しくない"}, "じゃあ箱にはクッキーを詰めるのだ！"),
}


def quip_reply(key, context):
    previous = re.search(r"直前に自分からこう話しかけた。『([^『』]+)』", context)
    if not previous:
        return None
    line = previous[1]
    if "雪だるまの鼻" in line:
        if key in ("にんじん", "人参", "ニンジン", "にんじんがいい"):
            return "にんじんだね！うさぎに見つからないようにするのだ。"
        if key in ("エビフライ", "えびふらい", "海老フライ", "エビフライがいい"):
            return "エビフライの鼻！しっぽの向きが大事なのだ。"
    for question, (yes, positive, no, negative) in _QUIP_REPLIES.items():
        if question in line:
            if key in yes:
                return positive
            if key in no:
                return negative
    return None
