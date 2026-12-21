"""Measurements on the arranged lead, in playback order."""

from collections import Counter

from score import PPQ, name, tempo


def register(lead, speed):
    durations = Counter()
    for n in lead:
        durations[n.key] += n.end - n.start
    low, high = min(durations), max(durations)
    center = durations.most_common(1)[0][0]
    return (f"最低音 {name(low)}　最高音 {name(high)}　幅 {high-low}半音\n"
            f"合計で最も長く鳴る音は {name(center)} です。")


def widest_leap(lead, speed):
    if len(lead) < 2:
        return "2音以上を選んでください。"
    i = max(range(1, len(lead)), key=lambda j: abs(lead[j].key-lead[j-1].key))
    a, b = lead[i-1].key, lead[i].key
    if a == b:
        return "すべて同じ高さです。"
    direction = "上がります" if b > a else "下がります"
    return f"{i}音目の{name(a)}から{i+1}音目の{name(b)}へ、{abs(b-a)}半音{direction}。"


def pauses(lead, speed):
    gaps = [b.start-a.end for a, b in zip(lead, lead[1:]) if b.start > a.end]
    if not gaps:
        return "音と音の間に休みはありません。"
    ratio = sum(gaps) / (lead[-1].end-lead[0].start)
    longest = round(max(gaps) * tempo(speed) / (1000*PPQ))
    return f"曲中の休みは{len(gaps)}か所、演奏の{ratio:.1%}です。最長は{longest}msです。"


REPORTS = (
    ("息継ぎと休符の割合", pauses),
    ("一番大きい跳躍", widest_leap),
    ("音域と中心の音", register),
)
