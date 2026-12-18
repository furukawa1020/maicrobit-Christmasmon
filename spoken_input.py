"""聞き直した呼びかけの整理と、数値を使う質問の表記ゆれの吸収。"""

import re


_DIGIT_MAP = str.maketrans("〇零一二三四五六七八九点", "00123456789.")
_PLACES = re.compile(r"(?:([1-9]?)千)?(?:([1-9]?)百)?(?:([1-9]?)十)?([1-9]?)")


def _spoken_number(match):
    raw = match[0]
    integer, point, fraction = raw.translate(_DIGIT_MAP).partition(".")
    if point and not fraction.isdecimal():
        return raw
    if integer.isdecimal():
        return integer + point + fraction
    places = _PLACES.fullmatch(integer)
    if not places or not integer:
        return raw
    # A bare 十 means ten, while a missing 十 contributes nothing.
    value = sum(int(word or "1") * unit for word, unit in zip(places.groups(), (1000, 100, 10))
                if word is not None)
    return str(value + int(places[4] or "0")) + point + fraction


def spoken_numbers(key):
    """Use only while matching numeric questions, never to rewrite a user's text."""
    return re.sub(r"[0-9〇零一二三四五六七八九十百千][0-9〇零一二三四五六七八九十百千点.]*", _spoken_number, key)


_BREAK = r"[\s、,。！？!?]+"
_CALL = rf"(?:(?:ねえ|ねぇ)(?:{_BREAK})?)?(?:サンタ|さんた)[もモ]ー?[んン]{_BREAK}"
_FILLER = re.compile(rf"^(?:(?:えー?っ?と|あのー?|えー|あー){_BREAK})+(?={_CALL})")
_REPEATED = re.compile(rf"^(?:{_CALL}){{2,}}(?!{_CALL})(?=[ぁ-んァ-ヶ一-龥A-Za-z0-9])")


def tidy_call(text):
    # Keep the name for the routing that follows. Only collapse distinct
    # calls before an actual request, not a line made entirely of repeats.
    text = _FILLER.sub("", text, count=1)
    return _REPEATED.sub("サンタもん、", text, count=1)
