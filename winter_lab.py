"""Short-lived observations from paired light and magnetic readings."""
from collections import deque
import re

from sensor_talk import light_level, magnetic_field
from spoken_input import spoken_numbers


def reading(context):
    light, field = light_level(context), magnetic_field(context)
    if light is not None and field is not None:
        return light, field


def describe(pair):
    return f"明るさは{pair[0]}、磁場は{pair[1]}マイクロテスラ"


class WinterLab:
    def __init__(self):
        self.pairs = deque(maxlen=20)

    def reply(self, key, context):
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
