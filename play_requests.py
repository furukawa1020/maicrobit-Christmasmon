"""会話中の短い指示を、音声と文字入力で同じように扱う。"""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class TimedPause:
    seconds: int


def request_key(text):
    key = re.sub(r"[\s、。!！,.♪〜～]+", "", unicodedata.normalize("NFKC", text))
    return re.sub(r"^(?:ねえ|ねぇ)?(?:(?:サンタ|さんた)(?:もん|モン|さん))?", "", key)


def pause_seconds(text):
    """None is ordinary speech. Zero is a request with an invalid duration."""
    key = request_key(text).rstrip("?")
    match = re.fullmatch(
        r"(?:今から)?([0-9]+|[一二三四五六七八九十]+)(秒|分)間?(?:だけ)?"
        r"(?:静かにし[てろ]|しずかにし[てろ]|黙って|だまって|しゃべらないで|喋らないで|おしゃべりを?休んで)"
        r"(?:ください|下さい|お願い(?:します)?|ほしい|くれる|くれ|よ|ね)*", key)
    if not match:
        # Never turn an unrecognised duration into a permanent OFF.
        if re.search(r"(?:[0-9一二三四五六七八九十百半]+)(?:秒|分|時間)", key):
            from chatter import mode_request
            if mode_request(text) is False:
                return 0
        return None
    number, unit = match.groups()
    digits = "〇一二三四五六七八九"
    if number.isdecimal():
        count = int(number)
    elif re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?", number):
        tens, ones = number.split("十")
        count = 10 * digits.index(tens or "一") + digits.index(ones or "〇")
    elif len(number) == 1:
        count = digits.index(number)
    else:
        return 0
    seconds = count * (60 if unit == "分" else 1)
    return seconds if 1 <= seconds <= 300 else 0
