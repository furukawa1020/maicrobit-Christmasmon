"""Short, deterministic arrangements for the live instrument."""
import re

from concert import Performance
from play_requests import request_key
from spoken_input import spoken_numbers


MAJOR = (72, 74, 76, 77, 79, 81, 83)


def degree(index):
    octave, offset = divmod(index, 7)
    return MAJOR[offset] + 12 * octave

def arrange(text, notes, hits, saved=()):
    key = spoken_numbers(request_key(text))
    if m := re.fullmatch(r"([0-9]{1,5})分割で([0-9]{1,5})回ドラム(?:を叩いて)?", key):
        slots, count = map(int, m.groups())
        if not 4 <= slots <= 16 or not 1 <= count <= slots:
            return "4〜16分割で、打つ回数は1から分割数までだよ。"
        # Spread each cycle's onsets over an integer pulse grid, starting at zero.
        offsets = tuple((i * slots // count) * .2 for i in range(2 * count))
        return Performance(f"{slots}分割で{count}打", (), hits=offsets)
    if m := re.fullmatch(r"([0-9]+)対([0-9]+)のリズム(?:を鳴らして)?", key):
        a, b = map(int, m.groups())
        if min(a, b) < 2 or max(a, b) > 9:
            return "それぞれ2〜9の間で指定してね。"
        bells = tuple(i * 2 / a for i in range(2 * a))
        drums = tuple(i * 2 / b for i in range(2 * b))
        return Performance(f"ベル{a}対ドラム{b}", (79,) * len(bells), hits=drums, bell_times=bells)

    if key.rstrip("?") in ("ドラムのテンポは", "ドラムのテンポを教えて"):
        if not hits:
            return "先に光のドラムで4拍を刻んでね。"
        # Least squares slope of the four timestamps against beat indices.
        step = sum((i - 1.5)*t for i, t in enumerate(hits)) / 5
        center = sum(hits) / 4
        drift = max(abs(t - center - (i-1.5)*step) for i, t in enumerate(hits))
        return f"推定 {60/step:.1f} BPM　最大のずれ {drift*1000:.0f} ミリ秒"

    if key in ("ドラムを揃えて", "ドラムをそろえて"):
        if not hits:
            return "光のドラムで4拍を刻んでから揃えよう。"
        span = hits[-1] - hits[0]
        return Performance("拍を揃えたドラム", (), hits=(0, span/3, 2*span/3, span))

    if key in ("ベルをハモって", "ベルをはもって", "ベルでハモって"):
        if not notes:
            return "まずベル作曲で4音を選んでね。"
        lower = tuple(degree(MAJOR.index(n)-2) for n in notes)
        return Performance("ベルのハーモニー", notes, harmony=lower)

    if key in ("ベルで返事して", "ベルでお返事して", "ベルでお返事", "ベルの返事を聞かせて"):
        if not notes:
            return "まずベル作曲で4音を選んでね。"
        anchor = MAJOR.index(notes[0])
        reply = tuple(degree(2*anchor - MAJOR.index(n)) for n in notes[:3]) + (notes[0],)
        return Performance("ベルの返歌", notes + reply)

    if key in ("ベルをスイングして", "ベルをスウィングして"):
        if not notes:
            return "まずベル作曲で4音を選んでね。"
        beat = (hits[-1] - hits[0]) / 3 if hits else .5
        times = (0., beat*4/3, beat*2, beat*10/3)
        return Performance("ベルのスイング", notes, bell_times=times)

    if m := re.fullmatch(r"ベルを([0-9]+)半音(上げて|下げて)", key):
        shift = int(m[1])
        if not 1 <= shift <= 12:
            return "1〜12半音の間で選んでね。"
        if not notes:
            return "まずベル作曲で4音を選んでね。"
        if m[2] == "下げて":
            shift = -shift
        return Performance(f"ベル {shift:+d}半音", tuple(n+shift for n in notes))

    if key in ("ベルを預けて", "ベルをあずけて"):
        return "keep_bells" if notes else "先にベルを作曲してね。"
    if key in ("預けたベルを鳴らして", "預けたベルを演奏して"):
        return Performance("預けたベル", saved) if saved else "まず「ベルを預けて」と言ってね。"

    if key in ("2人のベルを合奏して", "ふたりのベルを合奏して"):
        if not saved:
            return "一人目は「ベルを預けて」と言ってね。"
        if not notes:
            return "二人目のベルを作ってね。"
        return Performance("二人のベル", notes, harmony=saved)

    return None
