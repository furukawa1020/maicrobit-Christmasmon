"""Compare successive hummed phrases without saving recordings or using a model."""

import csv
from io import StringIO
import tkinter as tk

from score import FPS, PPQ, original


def comparison(reference, attempt):
    """Trim both lead-ins and place one beat of silence between the two scores."""
    if not reference or not attempt:
        return []
    lead = reference[0].start
    first = [n._replace(start=n.start-lead, end=n.end-lead, source=-1-i)
             for i, n in enumerate(reference)]
    shift = first[-1].end + PPQ - attempt[0].start
    return first + [n._replace(start=n.start+shift, end=n.end+shift) for n in attempt]


def single_pitch(reference, attempt):
    # A common key lets us hear onset and release differences on their own.
    return [n._replace(key=60) for n in comparison(reference, attempt)]


def steady_pitch(reference, attempt):
    """Use separated eighth notes, including a short gap between repeated pitches."""
    def evenly(notes):
        return [n._replace(start=i*PPQ//2, end=i*PPQ//2 + 2*PPQ//5) for i, n in enumerate(notes)]

    return comparison(evenly(reference), evenly(attempt))


def pitch_match(reference, attempt):
    """Weighted edit distance between semitone steps, independent of starting pitch."""
    def steps(notes):
        return [b.key - a.key for a, b in zip(notes, notes[1:])]

    target, sung = steps(reference), steps(attempt)
    if not target or not sung:
        return None
    # Missing or adding an interval costs four points. A near miss costs less.
    gap = 4
    row = [i*gap for i in range(len(sung)+1)]
    for i, expected in enumerate(target, 1):
        current = [i*gap]
        for j, actual in enumerate(sung, 1):
            change = min(gap, abs(actual-expected))
            current.append(min(row[j]+gap, current[-1]+gap, row[j-1]+change))
        row = current
    worst = gap * max(len(target), len(sung))
    return round(100 * (worst-row[-1]) / worst)


def typical_shift(shifts):
    ordered = sorted(shifts)
    # Any integer between the middle two minimizes total absolute error.
    # In a tie, prefer the shift closest to the singer's first note.
    low, high = ordered[(len(shifts)-1)//2], ordered[len(shifts)//2]
    return min(high, max(low, shifts[0]))


def overlay(reference, attempt):
    """Project reference notes onto the attempt's time axis, in board frames."""
    if not reference or not attempt:
        return ()
    if len(reference) == len(attempt):
        shift = typical_shift([b.key-a.key for a, b in zip(reference, attempt)])
    else:
        # No reliable one-to-one pairing. Align the first notes instead.
        shift = attempt[0].key - reference[0].key
    ratio = (attempt[-1].end-attempt[0].start) / (reference[-1].end-reference[0].start)
    unit = FPS / 1000
    return tuple(((attempt[0].start + (n.start-reference[0].start)*ratio)*unit,
                  (n.end-n.start)*ratio*unit, n.key+shift) for n in reference)


def matched_reference(reference, attempt):
    """Audition the same projected guide the singer sees, with integer MIDI ticks."""
    if len(reference) != len(attempt) or len(reference) < 2:
        return ()
    projected = overlay(reference, attempt)
    ticks = 1000 // FPS
    adjusted = tuple(n._replace(start=round(a*ticks), end=round((a+d)*ticks), key=k)
                     for n, (a, d, k) in zip(reference, projected))
    # Unusually wide imported scores can exceed MIDI's range after transposition.
    if all(0 <= n.key <= 127 and n.start < n.end for n in adjusted):
        return adjusted
    return ()


def practice_csv(reference, attempt):
    """Report signed differences from the same guide used for matched playback."""
    guide = matched_reference(reference, attempt)
    if not guide:
        return b""
    output = StringIO(newline="")
    rows = csv.writer(output)
    rows.writerow(("音番号", "調整後のお手本MIDI", "今回MIDI", "音程差（半音）", "入りのずれ（ms）", "終わりのずれ（ms）"))
    for i, (target, sung) in enumerate(zip(guide, attempt), 1):
        rows.writerow((i, target.key, sung.key, sung.key-target.key,
                       sung.start-target.start, sung.end-target.end))
    return output.getvalue().encode("utf-8-sig")


def duet(reference, attempt):
    """Keep simultaneous notes on separate MIDI channels, even at unison."""
    guide = matched_reference(reference, attempt)
    if not guide:
        return []
    origin = attempt[0].start
    lead = [n._replace(start=n.start-origin, end=n.end-origin) for n in attempt]
    return lead + [n._replace(start=n.start-origin, end=n.end-origin, channel=1, source=-1-i)
                   for i, n in enumerate(guide)]


def pitch_miss(reference, attempt):
    """Ignore a constant transposition, then identify the largest pitch error."""
    if len(reference) != len(attempt) or len(reference) < 2:
        return
    shifts = [sung.key - ref.key for ref, sung in zip(reference, attempt)]
    shift = typical_shift(shifts)
    errors = [s-shift for s in shifts]
    index = max(range(len(errors)), key=lambda i: abs(errors[i]))
    if errors[index]:
        return index, errors[index]


def pitch_hint(reference, attempt):
    miss = pitch_miss(reference, attempt)
    if not miss:
        return ""
    index, error = miss
    direction = "高い" if error > 0 else "低い"
    distance = "半音" if abs(error) == 1 else f"{abs(error)}半音"
    return f"{index+1}音目が{distance}{direction}"


def drill(reference, attempt, *, rhythm=False, duration=False):
    """Loop just the problem note and its immediate neighbors, with a breath before each pass."""
    if duration:
        reference = matched_reference(reference, attempt)
        if not reference:
            return []
        errors = [abs((a.end-a.start)-(b.end-b.start)) for a, b in zip(reference, attempt)]
        index = max(range(len(errors)), key=errors.__getitem__)
        if not errors[index]:
            return []
    elif rhythm:
        delays = rhythm_errors(reference, attempt)
        if not delays:
            return []
        delay, position, _ = max(delays, key=lambda item: abs(item[0]))
        reference = matched_reference(reference, attempt)
        if not delay or not reference:
            return []
        index = position - 1
    else:
        miss = pitch_miss(reference, attempt)
        if not miss:
            return []
        index, _ = miss
    focus = slice(max(0, index-1), index+2)
    pair = comparison(reference[focus], attempt[focus])
    return [n._replace(start=n.start+PPQ, end=n.end+PPQ) for n in pair]


def gap_hint(reference, attempt):
    """Identify a single added or dropped note only when its position is unique."""
    if abs(len(reference)-len(attempt)) != 1 or min(len(reference), len(attempt)) < 2:
        return ""
    missing = len(reference) > len(attempt)
    longer, shorter = (reference, attempt) if missing else (attempt, reference)
    found = None
    for index in range(len(longer)):
        other = longer[:index] + longer[index+1:]
        shifts = {a.key-b.key for a, b in zip(other, shorter)}
        if len(shifts) == 1:
            if found is not None:
                return ""  # repeated notes or a scale may allow several alignments
            found = index + 1
    if found is None:
        return ""
    return f"お手本の{found}音目が抜けたかも" if missing else f"今回の{found}音目が余分かも"


def rhythm_errors(reference, attempt):
    """Compare boundaries in the singer's tempo, omitting the count-in."""
    if len(reference) != len(attempt) or len(reference) < 2:
        return ()
    target_span = reference[-1].end - reference[0].start
    sung_span = attempt[-1].end - attempt[0].start
    deviations = []
    for i, (ref, sung) in enumerate(zip(reference, attempt), 1):
        for edge, before, after in (("入り", ref.start, sung.start), ("終わり", ref.end, sung.end)):
            projected = (before - reference[0].start) * sung_span / target_span
            delay = after - attempt[0].start - round(projected)
            deviations.append((delay, i, edge))

    # First onset and last release are fixed by normalization. Judge the rest
    # relative to the average span per note, including rests between notes.
    return deviations[1:-1]


def rhythm_feedback(reference, attempt):
    count = len(reference)
    delays = rhythm_errors(reference, attempt)
    if not delays:
        summary = f"音数　お手本{count}音・今回{len(attempt)}音"
        hint = gap_hint(reference, attempt)
        return f"{summary}　{hint}" if hint else summary
    sung_span = attempt[-1].end - attempt[0].start
    mean_error = sum(abs(delay) for delay, _, _ in delays) / len(delays)
    if not mean_error:
        return "リズム 100%"
    score = min(99, max(0, round(100 * (1 - mean_error * count / sung_span))))
    delay, index, edge = max(delays, key=lambda item: abs(item[0]))
    timing = "遅い" if delay > 0 else "早い"
    return f"リズム {score}%　{index}音目の{edge}が{abs(delay)}ms{timing}"


class PracticeHistory:
    """Accumulate only completed attempts, never a replay of a previous take."""

    def __init__(self):
        self.count = self.best = 0
        self.previous = self.difference = None
        self.pending = 0
        self.latest = ()
        self.best_take = ()

    def observe(self, phase, reference, score):
        if phase == 1:
            self.latest = ()
            self.pending = 1
        elif phase == 2 and self.pending == 1:
            self.pending = 2
        elif phase in (0, 3):
            if phase == 0 and self.pending == 2:
                self.latest = tuple(score)
                match = pitch_match(reference, score)
                if match is not None:
                    self.count += 1
                    if not self.best_take or match > self.best:
                        self.best, self.best_take = match, self.latest
                    if self.previous is not None:
                        self.difference = match - self.previous
                    self.previous = match
            self.pending = 0

    def summary(self):
        if not self.count:
            return ""
        change = "" if self.difference is None else f"　前回比 {self.difference:+d} ポイント"
        return f"練習 {self.count}回　音程ベスト {self.best}%{change}"


class Practice(tk.Frame):
    """Keep one reference score only while this window and board stay connected."""

    def __init__(self, window, panel, shortcut, listen, stop, redraw):
        super().__init__(window, bg=window["bg"], padx=panel.px(18))
        self.reference = self.score = ()
        self.history = PracticeHistory()
        self.attempted = False
        self.idle = False
        self.stop = stop
        self.redraw = redraw
        self.toggle = panel.button(self, "本体の曲をお手本に", self.toggle_reference)
        self.toggle.bind("<KeyPress-space>", shortcut)
        self.toggle.pack(side="left", padx=(0, panel.px(9)))
        self.listen = panel.button(self, "聴く", listen)
        self.listen.bind("<KeyPress-space>", shortcut)
        self.listen.pack(side="left", padx=(0, panel.px(9)))
        self.status = panel.label(self, "", 10, "#10473e", True)
        self.status.pack(side="left", fill="x", expand=True)

    def update_score(self, notes, phase, connected):
        self.idle = not phase and connected
        self.score = tuple(original(notes))
        if not connected:
            self.reference = ()
            self.attempted = False
            self.history = PracticeHistory()
        elif self.reference:
            if phase == 1:
                self.attempted = True
            self.history.observe(phase, self.reference, self.score)
        self.refresh()

    def toggle_reference(self):
        self.set_reference(() if self.reference else self.score)

    def set_reference(self, notes):
        self.stop()
        self.reference = tuple(notes)
        self.history = PracticeHistory()
        self.attempted = False
        self.refresh()
        self.redraw()

    def refresh(self):
        self.toggle.configure(text="お手本を解除" if self.reference else "本体の曲をお手本に",
                              state="normal" if self.reference or len(self.score) >= 2 else "disabled")
        self.listen.configure(state="normal" if self.reference and self.idle else "disabled")
        text = self.feedback()
        if self.history.count:
            text += "\n" + self.history.summary()
        self.status.configure(text=text)

    def feedback(self):
        if not self.reference:
            return "2音以上で練習しよう。「練習」からPCの譜面もお手本にできるよ。"
        if not self.attempted or not self.score:
            return f"お手本 {len(self.reference)}音　次の鼻歌は違うキーで歌ってもいいよ。"
        match = pitch_match(self.reference, self.score)
        timing = rhythm_feedback(self.reference, self.score)
        if match is None:
            return timing
        hint = pitch_hint(self.reference, self.score)
        if hint:
            return f"音程 {match}%　{hint}\n{timing}"
        return f"音程 {match}%　{timing}"
