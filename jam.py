"""Short, deterministic arrangements for the live instrument."""
import re

from concert import Performance
from play_requests import request_key
from spoken_input import spoken_numbers


def arrange(text, notes, hits):
    key = spoken_numbers(request_key(text))
    if m := re.fullmatch(r"([0-9]{1,5})分割で([0-9]{1,5})回ドラム(?:を叩いて)?", key):
        slots, count = map(int, m.groups())
        if not 4 <= slots <= 16 or not 1 <= count <= slots:
            return "4〜16分割で、打つ回数は1から分割数までだよ。"
        # Spread each cycle's onsets over an integer pulse grid, starting at zero.
        offsets = tuple((i * slots // count) * .2 for i in range(2 * count))
        return Performance(f"{slots}分割で{count}打", (), hits=offsets)
    return None
