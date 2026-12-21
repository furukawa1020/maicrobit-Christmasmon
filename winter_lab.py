"""Short-lived observations from paired light and magnetic readings."""
from collections import Counter, deque
from math import hypot, isclose
import re
from statistics import correlation, linear_regression

from sensor_talk import light_level, magnetic_field
from spoken_input import spoken_numbers


def reading(context):
    light, field = light_level(context), magnetic_field(context)
    if light is not None and field is not None:
        return light, field


def describe(pair):
    return f"明るさは{pair[0]}、磁場は{pair[1]}マイクロテスラ"


SEAT = r"[ぁ-んァ-ヶ一-龥ーA-Za-z0-9]{1,8}席"


def guess_seat(samples, point):
    """Weighted three-neighbour vote including ties at the boundary."""
    light, field = point
    xs, ys = zip(*(pair for _, pair in samples))
    spread_x = max(max(xs) - min(xs), 1)
    spread_y = max(max(ys) - min(ys), 1)
    ranked = sorted((hypot((light-x)/spread_x, (field-y)/spread_y), name)
                    for name, (x, y) in samples)
    cutoff = ranked[min(len(ranked), 3)-1][0] if ranked[0][0] else 0
    votes = Counter()
    for distance, name in ranked:
        if distance > cutoff:
            break
        votes[name] += 1 / distance if distance else 1
    top = votes.most_common(2)
    if len(top) == 2 and isclose(top[0][1], top[1][1]):
        return None
    return top[0][0]


class WinterLab:
    def __init__(self):
        self.pairs = deque(maxlen=20)
        self.seats = {}

    def examples(self):
        return [(name, pair) for name, pairs in self.seats.items() for pair in pairs]

    def reply(self, key, context):
        forget = re.fullmatch(rf"({SEAT})の見本を消して", key)
        if forget:
            name = forget[1]
            if name not in self.seats:
                return f"{name}の見本はないのだ。"
            removed = self.seats.pop(name)
            return f"{name}の見本を{len(removed)}組消したよ！"
        if key in ("席当ての練習結果は", "席当ての成績は"):
            if len(self.seats) < 2 or any(len(v) < 2 for v in self.seats.values()):
                return "2席以上で、どの席も見本を2組以上教えてね！"
            rows = self.examples()
            correct = tied = 0
            example = ""
            for i, (name, pair) in enumerate(rows):
                predicted = guess_seat(rows[:i] + rows[i+1:], pair)
                if predicted == name:
                    correct += 1
                elif not predicted:
                    tied += 1
                elif not example:
                    example = f"{name}を{predicted}と間違えたよ。"
            return f"{len(rows)}組中{correct}組正解、同点は{tied}組なのだ。{example}"
        if key in ("どの席にいる", "どの席にいるの", "席を当てて"):
            if len(self.seats) < 2:
                return "「ここは赤い席と覚えて」で2席以上教えてね！"
            point = reading(context)
            if point is None:
                return "明るさと磁場が今はそろわないのだ。"
            name = guess_seat(self.examples(), point)
            if not name:
                return "同点で決められないよ。見本を増やしてね！"
            return f"光と磁場の見本から予想すると、{name}かな？"
        seat = re.fullmatch(rf"ここ(?:は|を)({SEAT})と(?:して)?覚えて", key)
        if seat:
            pair = reading(context)
            if pair is None:
                return "明るさと磁場が両方届いたら覚えるのだ。"
            name = seat[1]
            if name not in self.seats and len(self.seats) >= 6:
                return "覚えられるのは6席までなのだ。"
            examples = self.seats.setdefault(name, deque(maxlen=8))
            examples.append(pair)
            return f"{name}の見本を直近{len(examples)}組覚えたのだ！"
        if key in ("場所の見本は", "席の見本は"):
            if not self.seats:
                return "見本はまだないよ。「ここは赤い席と覚えて」と言ってね。"
            return "、".join(f"{k}は{len(v)}組" for k, v in self.seats.items()) + "なのだ。"
        if key in ("磁場予測の誤差は", "磁場の予測誤差は"):
            if len(self.pairs) < 4:
                return "予測を試すには、まず4組以上を記録してね！"
            errors = []
            pairs = list(self.pairs)
            for i, (level, field) in enumerate(pairs):
                x, y = zip(*(pairs[:i] + pairs[i+1:]))
                if len(set(x)) < 2:
                    return "1組隠すと明るさが一定になるよ。別の明るさで追加してね！"
                slope, intercept = linear_regression(x, y)
                errors.append(abs(slope * level + intercept - field))
            mean = round(sum(errors) / len(errors), 2)
            return f"1組ずつ隠したときの平均絶対誤差は約{mean:g}マイクロテスラなのだ。"
        prediction = re.fullmatch(r"明るさ([0-9]{1,3})で(?:の)?磁場を予測して", spoken_numbers(key))
        if prediction:
            if len(self.pairs) < 3:
                return "予測するには「同時に測って」で3組以上集めてね！"
            x, y = zip(*self.pairs)
            if len(set(x)) < 2:
                return "明るさが一定だよ。明るさを変えて測ろう！"
            level = int(prediction[1])
            if not min(x) <= level <= max(x):
                return f"測った範囲の{min(x)}から{max(x)}までで指定してね！"
            slope, intercept = linear_regression(x, y)
            estimate = slope * level + intercept
            if estimate < 0:
                return "予測した大きさが負になるよ。直線での予測は難しそうなのだ。"
            return f"明るさ{level}での磁場の予測は約{round(estimate, 1):g}マイクロテスラなのだ。"
        if re.fullmatch(r"(?:光|明るさ)と磁場の相関(?:係数)?(?:は|を教えて)?", key):
            if len(self.pairs) < 3:
                return "相関を見るには「同時に測って」で3組以上集めてね！"
            x, y = zip(*self.pairs)
            if len(set(x)) == 1 or len(set(y)) == 1:
                return "明るさか磁場が一定だと相関係数は求められないのだ。"
            r = round(correlation(x, y), 2)
            trend = "正" if r > 0 else "負" if r < 0 else "ほぼゼロ"
            return f"{len(x)}組の相関係数は約{r or 0:g}。{trend}の相関だよ！"
        if key in ("同時に測って", "明るさと磁場を同時に測って"):
            pair = reading(context)
            if pair is None:
                return "明るさと磁場が両方届いたら測れるのだ。"
            self.pairs.append(pair)
            return f"{describe(pair)}。直近{len(self.pairs)}組を記録したよ！"
        if key == "実験ノートを消して":
            self.pairs.clear()
            return "実験ノートを空にしたのだ。"
        match = re.fullmatch(r"実験ノートの([0-9]{1,3})番(?:目)?(?:は|を読んで)?", spoken_numbers(key))
        if match:
            index = int(match[1])
            if not 1 <= index <= len(self.pairs):
                return f"記録は{len(self.pairs)}組だけだよ。「同時に測って」で増やせるのだ。"
            return f"{index}番目の{describe(self.pairs[index-1])}なのだ。"
        return None
