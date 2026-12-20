"""本体の測定値について、会話の生成モデルを通さずに答える。"""

from collections import deque
from dataclasses import dataclass
from decimal import Decimal
import operator
import re
from statistics import linear_regression, median, pstdev

from spoken_input import spoken_numbers


@dataclass(frozen=True)
class Sensor:
    label: str
    unit: str
    aliases: tuple[str, ...]

    def read(self, context):
        # Board.context() gives light as a value out of 255.
        suffix = self.unit or "/255"
        match = re.search(rf"{self.label}は(-?\d+){suffix}", context)
        return int(match[1]) if match else None

    def describe(self, context):
        value = self.read(context)
        result = f"{value}{self.unit}" if value is not None else "測れない"
        return self.label + "は" + result


SENSORS = (
    Sensor("チップ温度", "度", ("温度", "チップの温度")),
    Sensor("明るさ", "", ("あかるさ",)),
    Sensor("磁場", "マイクロテスラ", ("地磁気", "磁力", "磁場の強さ")),
    Sensor("振られた回数", "回", ("振った回数", "揺らした回数")),
)
_BY_NAME = {name: sensor for sensor in SENSORS for name in (sensor.label, *sensor.aliases)}
_NAME = "(?:" + "|".join(_BY_NAME) + ")"


def sensor_numbers(key):
    if not re.match(_NAME, key):
        return key
    return spoken_numbers(key)


def pair_reply(key, context):
    match = re.fullmatch(rf"({_NAME})と({_NAME})(?:は|って|はどう|はどれくらい)?", key)
    if not match:
        return None
    first, second = (_BY_NAME[name] for name in match.groups())
    if first == second:
        return first.describe(context) + "。"
    return first.describe(context) + "。" + second.describe(context) + "。"


_COMPARISONS = {
    "以上": operator.ge, "以下": operator.le, "未満": operator.lt,
    "より低い": operator.lt, "より高い": operator.gt,
    "超えた": operator.gt, "超えてる": operator.gt, "超えている": operator.gt,
}


def _condition(key):
    match = re.fullmatch(
        rf"({_NAME})は?(マイナス|[-−])?([0-9]+(?:\.[0-9]+)?)(度|回|マイクロテスラ)?"
        rf"(?:を)?({'|'.join(_COMPARISONS)})(?:なの|の)?", key)
    if not match:
        return None
    name, sign, number, unit, comparison = match.groups()
    sensor = _BY_NAME[name]
    if unit and unit != sensor.unit:
        return None
    limit = Decimal(("-" if sign else "") + number)
    return sensor, _COMPARISONS[comparison], limit


def threshold_reply(key, context):
    parts = key.split("かつ")
    if len(parts) > 2:
        return None
    conditions = [_condition(part) for part in parts]
    if not all(conditions):
        return None
    answers = []
    for sensor, compare, limit in conditions:
        value = sensor.read(context)
        if value is None:
            return f"今は{sensor.label}を測れないのだ。"
        passed = compare(value, limit)
        if len(parts) == 1:
            verdict = "うん" if passed else "ううん"
            return f"{verdict}、{sensor.label}は{value}{sensor.unit}なのだ。"
        answers.append(f"{sensor.label}は{value}{sensor.unit}で" + ("合格" if passed else "条件外"))
    return "、".join(answers) + "なのだ。"


_BOUND = r"((?:マイナス|[-−])?\d+(?:\.\d+)?)(度|回|マイクロテスラ|%|パーセント)?"


def target_reply(key, context):
    match = re.fullmatch(
        rf"({_NAME})(?:は|が)?{_BOUND}まで(?:あと|後)?"
        r"(?:いくつ|どれくらい|何(度|回|マイクロテスラ))", key)
    if not match:
        return None
    name, number, unit, asked = match.groups()
    sensor = _BY_NAME[name]
    if any(u and u != sensor.unit for u in (unit, asked)):
        return "目標と差は同じセンサーの単位で聞いてね！"
    target = Decimal(number.replace("マイナス", "-").replace("−", "-"))
    if (sensor.label == "明るさ" or sensor.unit == "回") and not 0 <= target <= 255:
        return "目標は0から255の間で教えてね！"
    if sensor.unit == "回" and target != int(target):
        return "回数の目標は整数で教えてね！"
    value = sensor.read(context)
    if value is None:
        return f"今は{sensor.label}を測れないのだ。"
    delta = target - value
    if not delta:
        return f"{sensor.label}はちょうど目標どおりなのだ！"
    amount = f"{abs(delta):f}{sensor.unit}"
    if delta < 0:
        return f"{sensor.label}は目標を{amount}超えているのだ！"
    return f"{sensor.label}は目標まであと{amount}なのだ。"


def range_reply(key, context):
    match = re.fullmatch(
        rf"({_NAME})(?:は|が)?{_BOUND}(から|以上){_BOUND}(以下|未満|まで)?(?:の?間|の?範囲内)?", key)
    if not match:
        return None
    name, lower, unit1, separator, upper, unit2, end = match.groups()
    if separator == "以上" and end not in ("以下", "未満"):
        return None
    sensor = _BY_NAME[name]
    units = {u.replace("パーセント", "%") for u in (unit1, unit2) if u}
    percent = units == {"%"} and sensor.label == "明るさ"
    if units and not percent and units != {sensor.unit}:
        return "同じセンサーの単位で下限と上限を教えてね。"
    low, high = (Decimal(s.replace("マイナス", "-").replace("−", "-")) for s in (lower, upper))
    if low > high or (low == high and end == "未満"):
        return "その範囲は空っぽなのだ。小さい方から教えてね！"
    if percent and not 0 <= low <= high <= 100:
        return "明るさの割合は0から100パーセントで教えてね。"
    value = sensor.read(context)
    if value is None:
        return f"今は{sensor.label}を測れないのだ。"
    if percent:
        low, high = low * 255 / 100, high * 255 / 100
    inside = value >= low and (value < high if end == "未満" else value <= high)
    answer = "範囲内" if inside else "範囲外"
    return f"{sensor.label}は{value}{sensor.unit}。{answer}なのだ！"


def change_reply(key, context, baselines):
    if re.fullmatch(r"(?:さっきと比べて)?(?:明るさ|あかるさ)(?:は|が)?(?:基準から)?"
                    r"何(?:%|パーセント)(?:減った|増えた|変わった)(?:の|かな)?", key):
        sensor = _BY_NAME["明るさ"]
        value = light_level(context)
        if value is None:
            return "今は明るさを測れないのだ。"
        baseline = baselines.get(sensor)
        if baseline is None:
            return "先に「明るさを覚えて」って言ってね！"
        if not 0 < baseline <= 255:
            return "明るい所で、もう一度「明るさを覚えて」って言ってね！"
        if value == baseline:
            return "明るさの目盛りは基準と同じなのだ。"
        direction = "増えた" if value > baseline else "減った"
        percent = f"{abs(value - baseline) * 100 / baseline:.1f}".removesuffix(".0")
        return f"明るさの目盛りは基準から約{percent}%{direction}のだ。"
    match = re.fullmatch(
        rf"(?:(?:今|いま)の|さっきと比べて)?({_NAME})(?:の値)?(?:を|は)?"
        r"(覚えて(?:おいて)?|記録して|さっきと比べて|どれだけ変わった|どう変わった|変わった|前との差)"
        r"(?:の|かな|ください|ね)?", key)
    if not match:
        return None
    sensor, action = _BY_NAME[match[1]], match[2]
    value = sensor.read(context)
    if value is None:
        return f"今は{sensor.label}を測れないのだ。"
    if action.startswith(("覚えて", "記録")):
        baselines[sensor] = value
        return f"{sensor.label}の基準は{value}{sensor.unit}。覚えたのだ！"
    if sensor not in baselines:
        return f"先に「{sensor.label}を覚えて」って言ってね！"
    delta = value - baselines[sensor]
    # link.h sends shakes as uint8_t. A wrap and a restart are
    # indistinguishable, so don't infer how many events were missed.
    if sensor.unit == "回" and delta < 0:
        del baselines[sensor]
        return "回数が一周か再起動で戻ったかも。もう一度「振った回数を覚えて」と言ってね！"
    if not delta:
        return f"{sensor.label}は{value}{sensor.unit}のままなのだ。"
    direction = "増えた" if delta > 0 else "減った"
    return f"{sensor.label}は{abs(delta)}{sensor.unit}{direction}のだ。今は{value}{sensor.unit}だよ！"


def capabilities_reply(key, context):
    if re.fullmatch(r"(?:何(?:が|を)(?:測れる|はかれる|測れますか)(?:の)?|"
                    r"(?:使える|測れる)センサーは?(?:何|どれ)?|測れるものは?)", key):
        labels = [sensor.label for sensor in SENSORS if sensor.read(context) is not None]
        if not labels:
            if "未接続" in context:
                return "まだ本体がつながっていないのだ。USBでつないでね！"
            return "今は本体の測定値が届いていないのだ。"
        return "今わかるのは" + "、".join(labels) + "なのだ！"
    if re.fullmatch(r"(?:磁場|地磁気|磁力)(?:の強さ)?(?:は|を|が)?(?:測れる|わかる)(?:の)?", key):
        field = _BY_NAME["磁場"].read(context)
        if field is None:
            return "今は磁場のデータが届いていないのだ。"
        return f"磁場の強さは約{field}マイクロテスラなのだ！"
    if re.fullmatch(r"方角(?:は|が)?(?:わかる|分かる|測れる)?(?:の)?|北は?(?:どっち|どの方向|どこ)", key):
        return "磁場の強さだけでは方角はわからないのだ。"
    return None


def light_level(context):
    value = _BY_NAME["明るさ"].read(context)
    return value if value is not None and 0 <= value <= 255 else None


class ShadeRange:
    """Two fixed references, independent of the shadow password."""

    def __init__(self):
        self.high = self.low = None

    def reply(self, key, context):
        remember = re.fullmatch(r"(明るい|暗い)(?:方|ほう)を?覚えて(?:ね|ください)?", key)
        if not remember and not re.fullmatch(r"影(?:の濃さ)?は?何(?:パーセント|%)(?:かな|ですか)?", key):
            return None
        level = light_level(context)
        if level is None:
            return "今は明るさが測れないのだ。"
        if remember:
            if remember[1] == "明るい":
                self.high = level
            else:
                self.low = level
            return f"{remember[1]}方は{level}で覚えたのだ。"
        if self.low is None or self.high is None:
            return "「明るい方を覚えて」「暗い方を覚えて」で両方の明るさを教えてね！"
        if self.high - self.low < 20:
            return "明暗の差を20以上にして、もう一度覚えさせてね！"
        shade = round((self.high - level) * 100 / (self.high - self.low))
        return f"覚えた明暗で比べると、影の濃さは約{max(0, min(100, shade))}パーセントなのだ！"


class ShadowWord:
    """Remember a hand shadow for a guessing game, separate from measurements."""
    def __init__(self):
        self.target = None

    def reply(self, key, context):
        match = re.fullmatch(r"(?:光|ひかり)の(?:合言葉|あいことば)(?:を|は)?"
                             r"(覚えて|おぼえて|合ってる|あってる|合っている|確認して)(?:ね|ください)?", key)
        if not match:
            return None
        light = light_level(context)
        if light is None:
            return "明るさがわからないのだ。本体をつないでね！"
        if match[1] in ("覚えて", "おぼえて"):
            self.target = light
            return "覚えたよ！手の影を変えて、同じ明るさに戻せるかな？"
        if self.target is None:
            return "先に手で影を作って「光の合言葉を覚えて」と言ってね！"
        delta = light - self.target
        if abs(delta) <= 5:
            return f"正解！明るさの差は{abs(delta)}。秘密の扉が開いたのだ！"
        direction = "暗く" if delta > 0 else "明るく"
        return f"明るさの差は{abs(delta)}。もう少し{direction}してみてね！"


def shake_count(context):
    value = _BY_NAME["振られた回数"].read(context)
    return value if value is not None and 0 <= value <= 255 else None


def magnetic_field(context):
    value = _BY_NAME["磁場"].read(context)
    return value if value is not None and value >= 0 else None


def light_percent_reply(key, context):
    match = re.fullmatch(
        r"(?:明るさ|あかるさ)(?:は|が)?(?:最大の)?(?:何(?:%|パーセント)|"
        r"([0-9]{1,3}(?:\.[0-9]{1,2})?)(?:%|パーセント)(以上|以下|未満|超えた))", key)
    if not match:
        return None
    value = light_level(context)
    if value is None:
        return "今は明るさを測れないのだ。"
    # Compare fractions before rounding even if both would display as 50%.
    prefix = ""
    if match[1]:
        target = Decimal(match[1])
        if target > 100:
            return "明るさの目盛りは0から100パーセントなのだ。"
        passed = _COMPARISONS[match[2]](value * 100, target * 255)
        prefix = "うん、" if passed else "ううん、"
    percent = f"{value * 100 / 255:.1f}".removesuffix(".0")
    return f"{prefix}明るさの目盛りは最大の約{percent}%なのだ。"


def _append_sample(samples, sensor, value):
    values = samples.setdefault(sensor, deque(maxlen=5))
    values.append(value)
    return len(values)


def compare_average(key, context, samples):
    match = re.fullmatch(rf"({_NAME})は?(?:測定)?メモの平均(?:値)?(?:と比べてどう|との差は?|よりどう)", key)
    if not match:
        return None
    sensor = _BY_NAME[match[1]]
    values = samples.get(sensor)
    if not values:
        return f"{sensor.label}のメモはまだないのだ。"
    current = sensor.read(context)
    if current is None:
        return f"今は{sensor.label}が測れないのだ。"
    delta = current * len(values) - sum(values)
    if not delta:
        return f"{sensor.label}はメモの平均と同じなのだ！"
    amount = f"{abs(delta)/len(values):.2f}".rstrip("0").rstrip(".")
    direction = "上" if delta > 0 else "下"
    return f"{sensor.label}はメモの平均より約{amount}{sensor.unit}{direction}なのだ。"


def sample_reply(key, context, samples):
    count = re.fullmatch(rf"({_NAME})の(?:測定)?メモ(?:で|のうち)(.+?)は?何回(?:かな|ですか)?",
                         sensor_numbers(key))
    if count:
        condition = _condition(count[1] + count[2])
        if not condition:
            return "「温度のメモで20度以上は何回？」のように聞いてね！"
        sensor, compare, limit = condition
        values = samples.get(sensor)
        if not values:
            return f"{sensor.label}のメモはまだないのだ。"
        hits = sum(compare(value, limit) for value in values)
        return f"{sensor.label}のメモ{len(values)}回のうち、当てはまるのは{hits}回だよ！"
    pair = re.fullmatch(rf"(?:(?:今|いま)の)?({_NAME})と({_NAME})を?(?:一緒に|同時に)?"
                        r"メモして(?:ね|ください)?", key)
    if pair:
        sensors = [_BY_NAME[name] for name in pair.groups()]
        if sensors[0] == sensors[1]:
            return "違うセンサーを二つ教えてね！"
        if any(sensor.unit == "回" for sensor in sensors):
            return "回数は合計なのだ。明るさや温度をメモしてね！"
        readings = [(sensor, sensor.read(context)) for sensor in sensors]
        for sensor, value in readings:
            if value is None:
                return f"{sensor.label}が届かないので、どちらもメモしなかったのだ。"
        for sensor, value in readings:
            _append_sample(samples, sensor, value)
        return "、".join(f"{s.label}は{v}{s.unit}" for s, v in readings) + "。メモしたよ！"
    match = re.fullmatch(
        rf"(?:(?:今|いま)の)?({_NAME})(?:を|の)?(メモして|サンプルに追加して|平均|平均値|中央値|"
        r"傾向|変化の傾向|ばらつき|標準偏差|測定結果|測定メモを消して|メモを消して|"
        r"(?:最後|直近)の(?:測定)?メモを(?:消して|取り消して))"
        r"(?:は|を教えて|ください|ね)?", key)
    if not match:
        return None
    sensor, action = _BY_NAME[match[1]], match[2]
    if sensor.unit == "回":
        return "回数は合計なのだ。明るさや温度をメモしてね！"
    if action.startswith(("最後", "直近")):
        values = samples.get(sensor)
        if not values:
            return f"{sensor.label}のメモはまだないのだ。"
        removed = values.pop()
        if not values:
            del samples[sensor]
        return f"{sensor.label}の{removed}{sensor.unit}を取り消したのだ。残りは{len(values)}件だよ！"
    if action.endswith("消して"):
        samples.pop(sensor, None)
        return f"{sensor.label}の測定メモを消したのだ。"
    if action in ("メモして", "サンプルに追加して"):
        value = sensor.read(context)
        if value is None:
            return f"今は{sensor.label}が届かないので、メモできないのだ。"
        count = _append_sample(samples, sensor, value)
        return f"{sensor.label}は{value}{sensor.unit}。直近{count}回をメモしたのだ！"
    if sensor not in samples:
        return f"「{sensor.label}をメモして」で測定を始めてね！"
    values = samples[sensor]
    if action.endswith("傾向"):
        if len(values) < 3:
            return f"傾向を見るには、あと{3 - len(values)}回メモしてね！"
        # Samples are ordered but have no timestamps. Fit by observation index.
        slope = linear_regression(range(len(values)), values).slope
        if not slope:
            return f"{sensor.label}は直近{len(values)}回で増減の傾向がないのだ。"
        direction = "増える" if slope > 0 else "減る"
        return f"{sensor.label}は直近{len(values)}回で、一回あたり{abs(slope):g}{sensor.unit}{direction}傾向だよ！"
    if action in ("ばらつき", "標準偏差"):
        if len(values) < 2:
            return f"あと一回「{sensor.label}をメモして」って言ってね！"
        deviation = f"{pstdev(values):.2f}".rstrip("0").rstrip(".")
        return f"{sensor.label}の直近{len(values)}回の母標準偏差は{deviation}{sensor.unit}なのだ。"
    if action == "中央値":
        return f"{sensor.label}の直近{len(values)}回の中央値は{median(values):g}{sensor.unit}なのだ。"
    mean = f"{sum(values) / len(values):.2f}".rstrip("0").rstrip(".")
    return (f"{len(values)}回の平均は{mean}{sensor.unit}。"
            f"最小{min(values)}、最大{max(values)}なのだ。")
