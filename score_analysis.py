"""Measurements on the arranged lead, in playback order."""

from collections import Counter

from score import name


def register(lead, speed):
    durations = Counter()
    for n in lead:
        durations[n.key] += n.end - n.start
    low, high = min(durations), max(durations)
    center = durations.most_common(1)[0][0]
    return (f"最低音 {name(low)}　最高音 {name(high)}　幅 {high-low}半音\n"
            f"合計で最も長く鳴る音は {name(center)} です。")


REPORTS = (
    ("音域と中心の音", register),
)
