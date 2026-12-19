"""Tonal suggestions and non-destructive scale correction for hummed phrases."""

from typing import NamedTuple

from score import CHORD_NAMES


class Scale(NamedTuple):
    tonic: int
    minor: bool

    @property
    def degrees(self):
        return (0, 2, 3, 5, 7, 8, 10) if self.minor else (0, 2, 4, 5, 7, 9, 11)

    @property
    def label(self):
        return CHORD_NAMES[self.tonic] + (" マイナー" if self.minor else " メジャー")

    def nearest(self, key):
        if (key-self.tonic) % 12 in self.degrees:
            return key
        # Both neighbors of a chromatic note belong to the scale. Favor a
        # chord tone and break remaining ties downward, reserving ±1 octave.
        triad = (0, self.degrees[2], 7)
        choices = [p for p in (key-1, key+1) if 12 <= p <= 115]
        return max(choices, key=lambda p: (p-self.tonic) % 12 in triad)

    def correct(self, notes, first, last):
        selected = notes[first:last+1]
        result = tuple((a, d, self.nearest(key)) for a, d, key in selected)
        if result != selected:
            return notes[:first] + result + notes[last+1:], (first, last)


SCALES = tuple(Scale(tonic, minor) for minor in (False, True) for tonic in range(12))


def suggest(notes):
    """Rank scale coverage, then tonic-triad support and the final pitch."""
    weights = [0] * 12
    for _, duration, key in notes:
        weights[key % 12] += duration

    def fit(scale):
        times = [weights[(scale.tonic + degree) % 12] for degree in scale.degrees]
        tonic_triad = times[0] + times[2] + times[4]
        return sum(times), tonic_triad, times[0], scale.tonic == notes[-1][2] % 12

    return max(SCALES, key=fit)


def thirds(melody, direction):
    """Add a diatonic third. Preserve the performance of the original voice."""
    if not direction or not melody:
        return melody
    scale = suggest([(n.start, n.end-n.start, n.key) for n in melody])
    steps = scale.degrees
    harmony = []
    for note in melody:
        octave, chroma = divmod(note.key-scale.tonic, 12)
        # A chromatic passing note takes its harmony from the nearest degree.
        index = min(range(8), key=lambda i: abs((steps + (12,))[i] - chroma))
        wrap, target = divmod(index + 2*direction, 7)
        key = scale.tonic + (octave+wrap)*12 + steps[target]
        if not 0 <= key <= 127:
            key -= 12*direction
        harmony.append(note._replace(key=key, channel=1))
    return melody + harmony
