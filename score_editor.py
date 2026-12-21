"""Frame-accurate local edits. Never mutate a board message or its practice score."""

from collections import deque
import tkinter as tk

from score_scales import SCALES, suggest


FRAMES = 250


def trim_intro(notes, first, last):
    offset = notes[0][0]
    if offset:
        return tuple((a-offset, d, key) for a, d, key in notes), (first, last)


def breath(notes, first, last):
    if sum(notes[-1][:2]) + 10 <= FRAMES:
        later_notes = tuple((a+10, d, key) for a, d, key in notes[first:])
        return notes[:first] + later_notes, (first, last)


def close_gap(notes, first, last):
    previous_end = sum(notes[first-1][:2]) if first else 0
    gap = notes[first][0] - previous_end
    if gap:
        tail = tuple((a-gap, d, key) for a, d, key in notes[first:])
        return notes[:first] + tail, (first, last)


def retrograde_pitches(notes, first, last):
    chosen = notes[first:last+1]
    reverse = tuple((a, d, other[2]) for (a, d, _), other in zip(chosen, reversed(chosen)))
    if reverse != chosen:
        return notes[:first] + reverse + notes[last+1:], (first, last)


def rhythm_only(notes, first, last):
    chosen = notes[first:last+1]
    flat = tuple((a, d, chosen[0][2]) for a, d, _ in chosen)
    if flat != chosen:
        return notes[:first] + flat + notes[last+1:], (first, last)


def short_gaps(notes, first, last):
    edits = list(notes)
    for i in range(first, last):
        start, duration, key = notes[i]
        span = notes[i+1][0] - start
        if 0 < span - duration <= 4:
            edits[i] = start, span, key
    if tuple(edits) != notes:
        return tuple(edits), (first, last)


def roll(notes, first, last):
    parts = []
    for start, duration, key in notes[first:last+1]:
        count = max(1, round(duration/5))
        edges = [start + round(i*duration/count) for i in range(count+1)]
        parts.extend((a, b-a, key) for a, b in zip(edges, edges[1:]))
    if len(parts) > last-first+1:
        return notes[:first] + tuple(parts) + notes[last+1:], (first, first+len(parts)-1)


def grace(notes, first, last):
    start, duration, key = notes[last]
    # Leave the principal note at least as long as its ornament.
    if duration >= 6 and key > 12:
        ending = ((start, 3, key-1), (start+3, duration-3, key))
        return notes[:last] + ending + notes[last+1:], (first, last+1)


def pentatonic(notes, first, last):
    tonic = notes[first][2]
    scale = [key for key in range(12, 116) if (key-tonic) % 12 in (0, 2, 4, 7, 9)]
    # Break a tie toward the lower note. Clamp within the editable register.
    chosen = notes[first:last+1]
    mapped = tuple((a, d, min(scale, key=lambda k: abs(k-key))) for a, d, key in chosen)
    if mapped != chosen:
        return notes[:first] + mapped + notes[last+1:], (first, last)


def answer_up(notes, first, last):
    call = notes[first:last+1]
    offset = sum(call[-1][:2]) - call[0][0] + 5
    if sum(notes[-1][:2]) + offset > FRAMES or any(k+2 > 115 for _, _, k in call):
        return
    response = tuple((a+offset, d, key+2) for a, d, key in call)
    tail = tuple((a+offset, d, key) for a, d, key in notes[last+1:])
    return notes[:last+1] + response + tail, (last+1, last+len(call))


def pedal(notes, first, last):
    bass = notes[first][2] - 12
    if bass < 12:
        return
    parts = []
    for start, duration, key in notes[first:last+1]:
        if duration < 8:
            parts.append((start, duration, key))
            continue
        half = duration // 2
        parts.extend(((start, half, key), (start+half, duration-half, bass)))
    if len(parts) > last-first+1:
        return notes[:first] + tuple(parts) + notes[last+1:], (first, first+len(parts)-1)


def accelerando(notes, first, last):
    chosen = notes[first:last+1]
    origin = chosen[0][0]
    span = sum(chosen[-1][:2]) - origin

    def warp(frame):
        # Derivative falls from 1.5 to 0.5. Shared boundaries stay shared.
        x = frame - origin
        return origin + round(x*(3*span-x)/(2*span))

    parts = []
    for start, duration, key in chosen:
        a, b = warp(start), warp(start+duration)
        if a >= b:
            return
        parts.append((a, b-a, key))
    if tuple(parts) != chosen:
        return notes[:first] + tuple(parts) + notes[last+1:], (first, last)


def shift(notes, first, last, delta):
    chosen = notes[first:last+1]
    # Reserve an octave in either direction for the arrangement's transpose.
    if all(12 <= key+delta <= 115 for _, _, key in chosen):
        moved = tuple((a, d, key+delta) for a, d, key in chosen)
        return notes[:first] + moved + notes[last+1:], (first, last)


def raise_note(notes, first, last):
    return shift(notes, first, last, 1)


def lower_note(notes, first, last):
    return shift(notes, first, last, -1)


def split_note(notes, first, last):
    start, duration, key = notes[first]
    if first != last or duration < 2:
        return
    left = duration // 2
    pair = ((start, left, key), (start+left, duration-left, key))
    return notes[:first] + pair + notes[first+1:], (first+1, first+1)


def split_triplet(notes, first, last):
    start, duration, key = notes[first]
    if first != last or duration < 3:
        return
    boundaries = [start + round(duration*i/3) for i in range(4)]
    triplet = tuple((a, b-a, key) for a, b in zip(boundaries, boundaries[1:]))
    return notes[:first] + triplet + notes[first+1:], (first, first+2)


def trill(notes, first, last):
    start, duration, key = notes[first]
    # Alternate at most once per 80 ms. An odd count resolves to the original note.
    count = duration // 4
    if count % 2 == 0:
        count -= 1
    if first != last or count < 3 or key+2 > 115:
        return
    edges = [start + round(duration*i/count) for i in range(count+1)]
    parts = tuple((a, b-a, key+2*(i%2)) for i, (a, b) in enumerate(zip(edges, edges[1:])))
    return notes[:first] + parts + notes[last+1:], (first, first+count-1)


def merge_notes(notes, first, last):
    if first == last:
        return
    # Sum voiced time, not the gaps. Equal weights retain the earlier pitch.
    weights = {}
    for _, duration, key in notes[first:last+1]:
        weights[key] = weights.get(key, 0) + duration
    key = max(weights, key=weights.get)
    start = notes[first][0]
    end = notes[last][0] + notes[last][1]
    merged = (start, end-start, key)
    return notes[:first] + (merged,) + notes[last+1:], (first, first)


def make_rest(notes, first, last):
    remaining = notes[:first] + notes[last+1:]
    if remaining:
        # Preserve absolute times and clear selection to avoid deleting the next note.
        return remaining, (None, None)


def remove_phrase(notes, first, last):
    if first == 0 and last == len(notes)-1:
        return
    length = sum(notes[last][:2]) - notes[first][0]
    tail = tuple((a-length, d, key) for a, d, key in notes[last+1:])
    return notes[:first] + tail, (None, None)


def crop(notes, first, last):
    offset = notes[first][0]
    kept = tuple((a-offset, d, key) for a, d, key in notes[first:last+1])
    if kept != notes:
        return kept, (0, last-first)


def move(notes, first, last, delta):
    left = sum(notes[first-1][:2]) if first else 0
    right = notes[last+1][0] if last+1 < len(notes) else FRAMES
    if notes[first][0]+delta < left or sum(notes[last][:2])+delta > right:
        return
    shifted = tuple((a+delta, d, key) for a, d, key in notes[first:last+1])
    return notes[:first] + shifted + notes[last+1:], (first, last)


def earlier(notes, first, last):
    return move(notes, first, last, -1)


def later(notes, first, last):
    return move(notes, first, last, 1)


def resize(notes, first, last, delta):
    start, duration, key = notes[first]
    limit = notes[first+1][0] if first+1 < len(notes) else FRAMES
    length = duration + delta
    if first == last and 1 <= length <= limit-start:
        return notes[:first] + ((start, length, key),) + notes[first+1:], (first, first)


def lengthen(notes, first, last):
    return resize(notes, first, last, 1)


def shorten(notes, first, last):
    return resize(notes, first, last, -1)


def legato(notes, first, last):
    joined = tuple((notes[i][0], notes[i+1][0]-notes[i][0], notes[i][2])
                   for i in range(first, last))
    if joined != notes[first:last]:
        return notes[:first] + joined + notes[last:], (first, last)


def staccato(notes, first, last):
    short = tuple((a, (d+1)//2, key) for a, d, key in notes[first:last+1])
    if short != notes[first:last+1]:
        return notes[:first] + short + notes[last+1:], (first, last)


def connect_repeats(notes, first, last):
    joined = [notes[first]]
    for start, length, key in notes[first+1:last+1]:
        a, d, previous = joined[-1]
        if previous == key and start-(a+d) <= 3:
            joined[-1] = (a, start+length-a, key)
        else:
            joined.append((start, length, key))
    if len(joined) < last-first+1:
        return notes[:first] + tuple(joined) + notes[last+1:], (first, first+len(joined)-1)


def even_spacing(notes, first, last):
    start = notes[first][0]
    span = sum(notes[last][:2]) - start
    count = last-first+1
    edges = [start+round(i*span/count) for i in range(count+1)]
    equal = tuple((a, b-a, notes[first+i][2]) for i, (a, b) in enumerate(zip(edges, edges[1:])))
    if equal != notes[first:last+1]:
        return notes[:first] + equal + notes[last+1:], (first, last)


def passing_tones(notes, first, last):
    filled = [notes[first]]
    for start, length, key in notes[first+1:last+1]:
        a, d, previous = filled[-1]
        gap = start - (a+d)
        if 4 <= gap <= 15 and abs(key-previous) >= 3:
            filled.append((a+d, gap, (previous+key)//2))
        filled.append((start, length, key))
    if len(filled) > last-first+1:
        return notes[:first] + tuple(filled) + notes[last+1:], (first, first+len(filled)-1)


def rotate_pitches(notes, first, last):
    part = notes[first:last+1]
    rotated = tuple((a, d, other[2]) for (a, d, _), other in zip(part, part[1:]+part[:1]))
    if rotated != part:
        return notes[:first] + rotated + notes[last+1:], (first, last)


def return_trip(notes, first, last):
    # Mirror around the middle of the turning note so it sounds only once.
    if first == last:
        return
    added = notes[last][0] - notes[first][0]
    if sum(notes[-1][:2]) + added > FRAMES:
        return
    axis = 2*notes[last][0] + notes[last][1]
    back = tuple((axis-a-d, d, key) for a, d, key in reversed(notes[first:last]))
    tail = tuple((a+added, d, key) for a, d, key in notes[last+1:])
    return notes[:last+1] + back + tail, (first, last+len(back))


def fit_register(notes, first, last):
    """Minimize squared leaps across the phrase, then distance from the original."""
    part = notes[first:last+1]
    paths = [(0, 0, ())]
    for _, _, key in part:
        choices = range(60 + key % 12, 80, 12)
        paths = [min((cost + ((k-path[-1])**2 if path else 0), moved + abs(k-key), path + (k,))
                     for cost, moved, path in paths) for k in choices]
    pitches = min(paths)[2]
    folded = tuple((a, d, k) for (a, d, _), k in zip(part, pitches))
    if folded != part:
        return notes[:first] + folded + notes[last+1:], (first, last)


def dotted_pairs(notes, first, last):
    updated = list(notes)
    for i in range(first, last, 2):
        (a, left, key), (b, right, other) = notes[i:i+2]
        total = left + right
        head = min(total-1, (3*total+2)//4)
        updated[i] = (a, head, key)
        updated[i+1] = (b+head-left, total-head, other)
    if tuple(updated) != notes:
        return tuple(updated), (first, last)


def invert(notes, first, last):
    axis = notes[first][2]
    selected = notes[first:last+1]
    inverted = tuple((a, d, 2*axis-key) for a, d, key in selected)
    if inverted != selected and all(12 <= key <= 115 for _, _, key in inverted):
        return notes[:first] + inverted + notes[last+1:], (first, last)


def stretch(notes, first, last, *, faster):
    origin = notes[first][0]

    def boundary(frame):
        offset = frame - origin
        return origin + ((offset+1)//2 if faster else offset*2)

    end = sum(notes[last][:2])
    delta = boundary(end) - end
    if not delta or sum(notes[-1][:2]) + delta > FRAMES:
        return
    scaled = []
    for start, duration, key in notes[first:last+1]:
        # Scale both edges against a common origin to avoid accumulated rounding.
        a, b = boundary(start), boundary(start+duration)
        if a == b:
            return
        scaled.append((a, b-a, key))
    tail = tuple((a+delta, d, key) for a, d, key in notes[last+1:])
    return notes[:first] + tuple(scaled) + tail, (first, last)


def double_speed(notes, first, last):
    return stretch(notes, first, last, faster=True)


def half_speed(notes, first, last):
    return stretch(notes, first, last, faster=False)


def duplicate(notes, first, last):
    length = sum(notes[last][:2]) - notes[first][0]
    if sum(notes[-1][:2]) + length > FRAMES:
        return
    # Shift both the copied phrase and the following material by one phrase.
    tail = tuple((a+length, duration, key) for a, duration, key in notes[first:])
    return notes[:last+1] + tail, (last+1, last+1+last-first)


def short_outliers(notes, first, last):
    candidates = []
    for i in range(first+1, last):
        left, middle, right = notes[i-1:i+2]
        # At 50 fps, require 200 ms of the same pitch on either side of <=100 ms.
        if (middle[1] <= 5 and min(left[1], right[1]) >= 10
                and left[2] == right[2] != middle[2]
                and sum(left[:2]) == middle[0] and sum(middle[:2]) == right[0]):
            candidates.append(i)
    return candidates


def smooth_outliers(notes, first, last):
    candidates = short_outliers(notes, first, last)
    if not candidates:
        return
    updated = list(notes)
    # Work backwards so two outliers may share a stable supporting note.
    for i in reversed(candidates):
        start, _, key = updated[i-1]
        end = sum(updated[i+1][:2])
        updated[i-1:i+2] = [(start, end-start, key)]
    return tuple(updated), (first, last-2*len(candidates))


def octave_candidates(notes):
    candidates = {}
    for i in range(1, len(notes)-1):
        left, middle, right = (note[2] for note in notes[i-1:i+2])
        if abs(left-right) > 3:
            continue
        proposed = middle + (12 if middle < left else -12)
        if 12 <= proposed <= 115 and max(abs(proposed-left), abs(proposed-right)) <= 3:
            candidates[i] = proposed
    # An alternating octave figure has no clear "correct" register.
    return {i: key for i, key in candidates.items() if i-1 not in candidates and i+1 not in candidates}


def correct_octaves(notes, first, last):
    candidates = octave_candidates(notes)
    updated = list(notes)
    for i, key in candidates.items():
        if first <= i <= last:
            start, duration, _ = notes[i]
            updated[i] = (start, duration, key)
    if tuple(updated) != notes:
        return tuple(updated), (first, last)


class Editor:
    def __init__(self):
        self.reset()

    def reset(self, notes=()):
        self.original = self.notes = tuple(notes)
        self.pitches = ()
        self.rhythm = ()
        self.undo = deque(maxlen=128)
        self.redo = deque(maxlen=128)

    def paste_rhythm(self, notes, first, last):
        if len(self.rhythm) != last-first+1:
            return
        target = notes[first:last+1]
        origin = target[0][0]
        span = sum(target[-1][:2]) - origin
        source = self.rhythm[-1][1]
        replacement = []
        for (a, b), (_, _, key) in zip(self.rhythm, target):
            start, end = round(a*span/source), round(b*span/source)
            if start == end:
                return
            replacement.append((origin+start, end-start, key))
        if tuple(replacement) != target:
            return notes[:first] + tuple(replacement) + notes[last+1:], (first, last)

    def paste_intervals(self, notes, first, last):
        if len(self.pitches) != last-first+1:
            return
        offset = notes[first][2] - self.pitches[0]
        return self.paste_pitches(notes, first, last, offset)

    def paste_pitches(self, notes, first, last, offset=0):
        if len(self.pitches) != last-first+1:
            return
        target = notes[first:last+1]
        if not all(12 <= key+offset <= 115 for key in self.pitches):
            return
        replacement = tuple((a, d, key+offset) for (a, d, _), key in zip(target, self.pitches))
        if replacement != target:
            return notes[:first] + replacement + notes[last+1:], (first, last)

    @property
    def modified(self):
        return self.notes != self.original

    def apply(self, operation, selection, *, all_if_empty=False):
        if not self.notes or (selection is None and not all_if_empty):
            return
        target = selection or (0, len(self.notes)-1)
        result = operation(self.notes, *target)
        if result is None:
            return
        previous = selection or (None, None)
        if selection is None:
            result = result[0], previous
        return self.record(previous, result)

    def insert(self, frame, key, selection):
        if not 0 <= frame < FRAMES or not 12 <= key <= 115:
            return
        index = 0
        for start, duration, _ in self.notes:
            if start > frame:
                break
            if frame < start + duration:
                return
            index += 1
        limit = self.notes[index][0] if index < len(self.notes) else FRAMES
        note = (frame, min(10, limit-frame), key)
        notes = self.notes[:index] + (note,) + self.notes[index:]
        return self.record(selection or (None, None), (notes, (index, index)))

    def record(self, previous, result):
        self.undo.append(((self.notes, previous), result))
        self.redo.clear()
        self.notes, selected = result
        return selected

    def restore(self, redo):
        source, target = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if source:
            before, after = source.pop()
            target.append((before, after))
            self.notes, selected = after if redo else before
            return selected


class EditMenu(tk.Menubutton):
    def __init__(self, parent, panel, edit, restore):
        super().__init__(parent, text="編集 ▾", font=panel.face(10, True), bg="white",
                         fg="#10473e", bd=0, cursor="hand2", padx=panel.px(10), pady=panel.px(6))
        self.menu = tk.Menu(self, tearoff=False)
        self.configure(menu=self.menu)
        self.actions = (
            ("半音上げる", "↑", raise_note),
            ("半音下げる", "↓", lower_note),
            ("20ms 前へ", "Ctrl+←", earlier),
            ("20ms 後ろへ", "Ctrl+→", later),
            ("20ms 長く", "Ctrl+↑", lengthen),
            ("20ms 短く", "Ctrl+↓", shorten),
            ("中央で二音に分ける", "", split_note),
            ("三連符に分ける", "", split_triplet),
            ("トリル（全音上と交互に）", "", trill),
            ("つないで一音にする", "", merge_notes),
            ("休符にする", "Delete", make_rest),
            ("削除して後ろを詰める", "", remove_phrase),
            ("選択区間だけを残して先頭へ", "", crop),
            ("選択区間を直後に複製", "", duplicate),
        )
        self.phrase = tk.Menu(self.menu, tearoff=False)
        self.phrase_actions = (
            ("レガート（次の音まで伸ばす）", "", legato),
            ("スタッカート（半分の長さ）", "", staccato),
            ("反行（最初の音を軸に上下反転）", "", invert),
            ("音が跳ぶ所の短い休符に経過音を入れる", "", passing_tones),
            ("倍速（区間を短く）", "", double_speed),
            ("半速（区間を長く）", "", half_speed),
            ("音の長さを均等にする", "", even_spacing),
            ("60ms以内で切れた同音をつなぐ", "", connect_repeats),
            ("二音ごとに付点リズムを付ける", "", dotted_pairs),
            ("ド4〜ソ5に収めて跳躍を減らす", "", fit_register),
            ("最後の音で折り返す", "", return_trip),
            ("先頭の高さを末尾に送る", "", rotate_pitches),
        )
        self.variations = tk.Menu(self.menu, tearoff=False)
        self.variation_actions = (
            ("次第に速く（区間の長さを固定）", "", accelerando),
            ("長い音の後半に低い主音を挟む", "", pedal),
            ("100ms後に全音上で応答", "", answer_up),
            ("最初の音を主音にした長調の五音音階", "", pentatonic),
            ("最後の音に半音下の前打音", "", grace),
            ("約100msごとに同音を連打", "", roll),
            ("80ms以内の隙間をつなぐ", "", short_gaps),
            ("リズム練習（最初の高さに統一）", "", rhythm_only),
            ("音の高さだけを逆順にする", "", retrograde_pitches),
            ("直前の休符を削って詰める", "", close_gap),
            ("ここから200ms休みを入れる", "", breath),
        )
        self.groups = ((self.menu, self.actions), (self.phrase, self.phrase_actions),
                       (self.variations, self.variation_actions))
        for menu, actions in self.groups:
            for label, key, operation in actions:
                menu.add_command(label=label, accelerator=key, command=lambda op=operation: edit(op))

        self.menu.add_cascade(label="選択区間のアレンジ", menu=self.phrase)
        self.menu.add_cascade(label="リズムと変奏", menu=self.variations)
        self.variations.add_command(label="歌い出しを曲頭に合わせる", command=lambda: edit(trim_intro, all_if_empty=True))
        self.transfer = tk.Menu(self.menu, tearoff=False)
        self.menu.add_cascade(label="高さだけを写す", menu=self.transfer)
        self.transfer.add_command(label="高さをコピー", command=self.copy_pitches)
        self.transfer.add_command(label="高さを貼り付け", command=lambda: edit(self.editor.paste_pitches))
        self.transfer.add_command(label="最初の音に合わせて貼り付け",
                                  command=lambda: edit(self.editor.paste_intervals))
        self.rhythm = tk.Menu(self.menu, tearoff=False)
        self.menu.add_cascade(label="リズムだけを写す", menu=self.rhythm)
        self.rhythm.add_command(label="リズムをコピー", command=self.copy_rhythm)
        self.rhythm.add_command(label="リズムを貼り付け", command=lambda: edit(self.editor.paste_rhythm))
        self.octaves = self.menu.index("end") + 1
        self.menu.add_command(label="オクターブ補正", command=lambda: edit(correct_octaves, all_if_empty=True))
        self.outliers = self.menu.index("end") + 1
        self.menu.add_command(label="短音の補正", command=lambda: edit(smooth_outliers, all_if_empty=True))
        self.last_state = None
        self.scales = tk.Menu(self.menu, tearoff=False)
        self.menu.add_cascade(label="音階に合わせる", menu=self.scales)
        self.scales.add_command(label="調の候補", command=lambda: edit(self.suggested.correct, all_if_empty=True))
        self.modes = []
        for minor, label in enumerate(("メジャー", "マイナー")):
            mode = tk.Menu(self.scales, tearoff=False)
            self.modes.append(mode)
            self.scales.add_cascade(label=label, menu=mode)
            for scale in SCALES:
                if scale.minor == minor:
                    mode.add_command(label=scale.label, command=lambda s=scale: edit(s.correct, all_if_empty=True))

        self.menu.add_separator()
        self.menu.add_command(label="元に戻す", accelerator="Ctrl+Z", command=lambda: restore(False))
        self.menu.add_command(label="やり直す", accelerator="Ctrl+Y", command=lambda: restore(True))

    def copy_pitches(self):
        first, last = self.selection
        self.editor.pitches = tuple(key for _, _, key in self.editor.notes[first:last+1])
        self.refresh(self.editor, self.selection)

    def copy_rhythm(self):
        first, last = self.selection
        start = self.editor.notes[first][0]
        self.editor.rhythm = tuple((a-start, a+d-start) for a, d, _ in self.editor.notes[first:last+1])
        self.refresh(self.editor, self.selection)

    def refresh(self, editor, selection):
        state = editor.notes, selection, bool(editor.undo), bool(editor.redo), editor.pitches, editor.rhythm
        if self.last_state == state:
            return
        self.last_state = state
        self.editor, self.selection = editor, selection
        self.transfer.entryconfigure(0, state="normal" if selection else "disabled")
        can_paste = selection and editor.paste_pitches(editor.notes, *selection)
        self.transfer.entryconfigure(1, label=f"高さを貼り付け（{len(editor.pitches)}音）",
                                     state="normal" if can_paste else "disabled")
        intervals = selection and editor.paste_intervals(editor.notes, *selection)
        self.transfer.entryconfigure(2, state="normal" if intervals else "disabled")
        self.rhythm.entryconfigure(0, state="normal" if selection and selection[0] != selection[1] else "disabled")
        rhythm = selection and editor.paste_rhythm(editor.notes, *selection)
        self.rhythm.entryconfigure(1, label=f"リズムを貼り付け（{len(editor.rhythm)}音）",
                                   state="normal" if rhythm else "disabled")
        first, last = selection or (0, len(editor.notes)-1)
        count = sum(first <= index <= last for index in octave_candidates(editor.notes))
        self.menu.entryconfigure(self.octaves, label=f"オクターブ飛びを補正（{count}音）",
                                 state="normal" if count else "disabled")
        short = len(short_outliers(editor.notes, first, last))
        self.menu.entryconfigure(self.outliers, label=f"同音に挟まれた短音を補正（{short}音）",
                                 state="normal" if short else "disabled")
        self.suggested = suggest(editor.notes)
        scope = "選択区間" if selection else "曲全体"
        self.scales.entryconfigure(0, label=f"{scope}を候補の {self.suggested.label} に合わせる")
        for label, history in (("元に戻す", editor.undo), ("やり直す", editor.redo)):
            self.menu.entryconfigure(label, state="normal" if history else "disabled")
        for menu, actions in self.groups:
            for index, (_, _, operation) in enumerate(actions):
                valid = selection is not None and operation(editor.notes, *selection) is not None
                menu.entryconfigure(index, state="normal" if valid else "disabled")
        trim = editor.notes and editor.notes[0][0]
        self.variations.entryconfigure("歌い出しを曲頭に合わせる", state="normal" if trim else "disabled")
