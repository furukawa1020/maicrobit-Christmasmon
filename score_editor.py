"""Frame-accurate local edits. Never mutate a board message or its practice score."""

import tkinter as tk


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


class Editor:
    def __init__(self):
        self.reset()

    def reset(self, notes=()):
        self.original = self.notes = tuple(notes)

    @property
    def modified(self):
        return self.notes != self.original

    def apply(self, operation, selection):
        if selection is not None:
            result = operation(self.notes, *selection)
            if result is not None:
                self.notes, selected = result
                return selected


class EditMenu(tk.Menubutton):
    def __init__(self, parent, panel, edit):
        super().__init__(parent, text="編集 ▾", font=panel.face(10, True), bg="white",
                         fg="#10473e", bd=0, cursor="hand2", padx=panel.px(10), pady=panel.px(6))
        self.menu = tk.Menu(self, tearoff=False)
        self.configure(menu=self.menu)
        self.actions = (
            ("半音上げる", "↑", raise_note),
            ("半音下げる", "↓", lower_note),
            ("中央で二音に分ける", "", split_note),
            ("つないで一音にする", "", merge_notes),
            ("休符にする", "Delete", make_rest),
        )
        for label, key, operation in self.actions:
            self.menu.add_command(label=label, accelerator=key, command=lambda op=operation: edit(op))

    def refresh(self, editor, selection):
        for index, (_, _, operation) in enumerate(self.actions):
            valid = selection is not None and operation(editor.notes, *selection) is not None
            self.menu.entryconfigure(index, state="normal" if valid else "disabled")
