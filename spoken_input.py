"""聞き直した呼びかけを整理する。本文や引用の言葉には手を加えない。"""

import re


_BREAK = r"[\s、,。！？!?]+"
_CALL = rf"(?:(?:ねえ|ねぇ)(?:{_BREAK})?)?(?:サンタ|さんた)[もモ]ー?[んン]{_BREAK}"
_FILLER = re.compile(rf"^(?:(?:えー?っ?と|あのー?|えー|あー){_BREAK})+(?={_CALL})")
_REPEATED = re.compile(rf"^(?:{_CALL}){{2,}}(?!{_CALL})(?=[ぁ-んァ-ヶ一-龥A-Za-z0-9])")


def tidy_call(text):
    # Keep the name for the routing that follows. Only collapse distinct
    # calls before an actual request, not a line made entirely of repeats.
    text = _FILLER.sub("", text, count=1)
    return _REPEATED.sub("サンタもん、", text, count=1)
