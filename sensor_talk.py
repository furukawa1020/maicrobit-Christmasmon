"""本体の測定値について、会話の生成モデルを通さずに答える。"""

from dataclasses import dataclass
from decimal import Decimal
import operator
import re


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


def threshold_reply(key, context):
    match = re.fullmatch(
        rf"({_NAME})は?(マイナス|[-−])?([0-9]+(?:\.[0-9]+)?)(度|回|マイクロテスラ)?"
        rf"(?:を)?({'|'.join(_COMPARISONS)})(?:なの|の)?", key)
    if not match:
        return None
    name, sign, number, unit, comparison = match.groups()
    sensor = _BY_NAME[name]
    if unit and unit != sensor.unit:
        return None
    value = sensor.read(context)
    if value is None:
        return f"今は{sensor.label}を測れないのだ。"
    limit = Decimal(("-" if sign else "") + number)
    verdict = "うん" if _COMPARISONS[comparison](value, limit) else "ううん"
    return f"{verdict}、{sensor.label}は{value}{sensor.unit}なのだ。"
