"""Arrange and export the board's score without retaining microphone audio."""

import csv
from io import StringIO
import struct
from typing import NamedTuple


FPS = 50
PPQ = 500  # At 120 BPM one MIDI tick represents one millisecond.
TEMPO = 500_000  # microseconds per quarter note


NAMES = ("ド", "ド♯", "レ", "レ♯", "ミ", "ファ", "ファ♯", "ソ", "ソ♯", "ラ", "ラ♯", "シ")


def name(midi):
    return NAMES[midi % 12] + str(midi // 12 - 1)


class Note(NamedTuple):
    start: int
    end: int
    key: int
    source: int
    channel: int = 0


def original(notes):
    ticks = 1000 // FPS
    return [Note(a*ticks, (a+d)*ticks, key, i) for i, (a, d, key) in enumerate(notes)]


def phrase(notes, selection=None):
    score = original(notes)
    if selection is None:
        return score
    first, last = selection
    offset = score[first].start
    return [n._replace(start=n.start-offset, end=n.end-offset) for n in score[first:last+1]]


def quantize(score, step):
    """Snap to a grid, minimizing total squared timing error across the phrase."""
    # Subtract one mandatory cell for each finished note. Now all we need is a
    # nondecreasing sequence of boundaries. Pool adjacent blocks whose average
    # times run backwards, so a cluster of short notes can shift *both* ways.
    blocks = []
    for index, note in enumerate(score):
        for offset, tick in ((index, note.start), (index+1, note.end)):
            total, count = tick - offset*step, 1
            while blocks and blocks[-1][0]*count > total*blocks[-1][1]:
                previous, size = blocks.pop()
                total += previous
                count += size
            blocks.append((total, count))

    boundaries = []
    for total, count in blocks:
        cell = max(0, round(total / (count*step)))
        boundaries.extend([cell]*count)
    return [note._replace(start=(boundaries[2*i]+i)*step, end=(boundaries[2*i+1]+i+1)*step)
            for i, note in enumerate(score)]


def swing_tick(tick):
    """Delay each offbeat to the last third of its quarter note."""
    beat, within = divmod(tick, PPQ)
    value = 4*within if within <= PPQ//2 else 2*within+PPQ
    return beat*PPQ + round(value/3)


CANON_INTERVALS = {-12: "1オクターブ下", -7: "完全5度下", 0: "同じ高さ", 7: "完全5度上", 12: "1オクターブ上"}


def arrange(notes, semitones=0, reverse=False, grid=0, canon=False, swing=False, canon_beats=2,
            canon_interval=0):
    # The board reports MIDI keys 40-84, so ±1 octave stays well inside 0-127.
    score = [n._replace(key=n.key + semitones) for n in notes]
    if grid:
        score = quantize(score, grid)
    if reverse and score:
        # Reflect the sounding phrase, keeping the count-in at the front.
        axis = score[0].start + score[-1].end
        score = [n._replace(start=axis-n.end, end=axis-n.start) for n in reversed(score)]
    if swing:
        score = [n._replace(start=swing_tick(n.start), end=swing_tick(n.end)) for n in score]
    if canon:
        delay = canon_beats * PPQ

        def echo_key(note):
            key = note.key + canon_interval
            # Fold only the added voice back by an octave at MIDI boundaries.
            return key+12 if key < 0 else key-12 if key > 127 else key

        score += [n._replace(start=n.start+delay, end=n.end+delay, channel=1, key=echo_key(n))
                  for n in score]
    return score


CHORD_NAMES = ("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")
TRIADS = tuple((root, third) for root in range(12) for third in (4, 3))


def inversions(triad):
    """Close-position voicings in the accompaniment's G2–G4 register."""
    classes = {k % 12 for k in triad}
    pool = [key for key in range(43, 68) if key % 12 in classes]
    return [tuple(pool[i:i+3]) for i in range(len(pool)-2)]


def voice_leading(triads):
    """Minimize total semitone travel across three voices for the whole song."""
    if not triads:
        return ()
    # At each chord retain only the cheapest path ending at each voicing.
    # Ties prefer fewer deviations from the original root-position chords.
    paths = [(0, 0, ())]
    for triad in triads:
        following = []
        for voicing in inversions(triad):
            def extend(path):
                cost, changed, chords = path
                if chords:
                    cost += sum(abs(a-b) for a, b in zip(chords[-1], voicing))
                return cost, changed + (voicing != triad), chords + (voicing,)

            following.append(min(map(extend, paths)))
        paths = following
    return min(paths)[2]


def arpeggiate(spans, keys, source):
    """Fold overlapping melody and canon spans into a single sounding voice."""
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(merged[-1][1], end)
        else:
            merged.append((start, end))
    # Keep the eighth-note pulse through rests but play only where voices sound.
    origin = merged[0][0]
    step = PPQ // 2
    pattern = (*keys, keys[1])
    for start, end in merged:
        while start < end:
            index = (start-origin) // step
            edge = min(end, origin + (index+1)*step)
            yield Note(start, edge, pattern[index % 4], source, channel=2)
            start = edge


def waltz_notes(spans, source, root, keys):
    """A low downbeat and two lighter chord stabs on the song's beat grid."""
    origin = (-1-source)*3*PPQ
    first, last = min(a for a, _ in spans), max(b for _, b in spans)
    for beat in range(3):
        tick = origin + beat*PPQ
        start = max(first, tick)
        end = min(last, tick+PPQ, start + (4*PPQ//5 if beat == 0 else PPQ//2))
        if end > start:
            for key in ((root-12,) if beat == 0 else keys[1:]):
                yield Note(start, end, key, source, channel=2)


def accompaniment(melody, *, arpeggio=False, smooth=False, beats=2, waltz=False):
    """Choose major/minor triads by the time their pitch classes sound per group."""
    notes, names = [], []
    groups, triads = [], []
    length = max((n.end for n in melody), default=0)
    span = (3 if waltz else beats) * PPQ
    for left in range(0, length, span):
        right = left + span
        weights = [0] * 12
        spans = []
        for n in melody:
            a, b = max(left, n.start), min(right, n.end)
            if a < b:
                weights[n.key % 12] += b - a
                spans.append((a, b))
        if not spans:
            names.append("休")
            continue

        def fit(triad):
            root, third = triad
            covered = weights[root] + weights[(root+third) % 12] + weights[(root+7) % 12]
            return covered, weights[root]

        root, third = max(TRIADS, key=fit)
        names.append(CHORD_NAMES[root] + ("m" if third == 3 else ""))
        # Use negative source indices for chord highlights, distinct from melody notes.
        groups.append((spans, -len(names)))
        triads.append((48+root, 48+root+third, 55+root))

    voices = voice_leading(triads) if smooth else triads
    for (spans, source), keys, triad in zip(groups, voices, triads):
        if waltz:
            notes.extend(waltz_notes(spans, source, triad[0], keys))
        elif arpeggio:
            notes.extend(arpeggiate(spans, keys, source))
        else:
            start = min(a for a, _ in spans)
            end = max(b for _, b in spans)
            for key in keys:
                notes.append(Note(start, end, key, source, channel=2))
    return notes, names


class Event(NamedTuple):
    tick: int
    on: bool
    key: int
    source: int
    channel: int

    def message(self):
        status = (0x90 if self.on else 0x80) | self.channel
        if self.channel == 9:
            velocity = 90 if self.key == 76 else 60
        else:
            velocity = (80, 64, 48)[self.channel]
        return bytes((status, self.key, velocity if self.on else 0))


def events(notes):
    # At a shared boundary switch off the old note before starting the next.
    return sorted(Event(tick, on, n.key, n.source, n.channel) for n in notes
                  for tick, on in ((n.start, True), (n.end, False)))


def delta(ticks):
    """Encode a non-negative time difference as a MIDI variable-length quantity."""
    parts = [ticks & 127]
    while ticks >= 128:
        ticks >>= 7
        parts.append((ticks & 127) | 128)
    return bytes(reversed(parts))


def tempo(speed):
    """Microseconds per quarter note at a selected percentage of the original speed."""
    return round(TEMPO * 100 / speed)


CSV_HEADER = ("声部", "音名", "MIDI番号", "開始時刻（ms）", "長さ（ms）")


def csv_file(notes, speed=100, *, harmony=False):
    """A spreadsheet row per sounding note, including simultaneous voices."""
    output = StringIO(newline="")
    rows = csv.writer(output)
    rows.writerow(CSV_HEADER)
    voices = ("主旋律", "ハモリ" if harmony else "輪唱", "伴奏")
    micros = tempo(speed) / PPQ
    for n in sorted(notes, key=lambda note: (note.start, note.channel, note.key)):
        start, end = round(n.start*micros), round(n.end*micros)
        rows.writerow((voices[n.channel], name(n.key), n.key,
                       f"{start/1000:.3f}", f"{(end-start)/1000:.3f}"))
    return output.getvalue().encode("utf-8-sig")


def subtitle_file(notes, speed=100):
    """Render one SRT cue per melody note, leaving rests uncaptioned."""
    micros = tempo(speed)

    def stamp(tick):
        total_ms = round(tick * micros / (PPQ * 1000))
        seconds, millis = divmod(total_ms, 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"

    cues = []
    for note in sorted(n for n in notes if n.channel == 0):
        timing = f"{stamp(note.start)} --> {stamp(note.end)}"
        cues.append(f"{len(cues)+1}\r\n{timing}\r\n{name(note.key)}\r\n\r\n")
    return "".join(cues).encode("utf-8")


def _track(prefix, notes=()):
    track = bytearray(prefix)
    previous = 0
    for event in events(notes):
        track.extend(delta(event.tick - previous))
        track.extend(event.message())
        previous = event.tick
    track.extend(b"\x00\xff\x2f\x00")
    return struct.pack(">4sI", b"MTrk", len(track)) + track


def midi_file(notes, speed=100):
    """Standard MIDI format 0, including leading and intermediate rests."""
    header = struct.pack(">4sIHHH", b"MThd", 6, 0, 1, PPQ)
    return header + _track(b"\x00\xff\x51\x03" + tempo(speed).to_bytes(3, "big"), notes)


def midi_parts(notes, speed=100, *, harmony=False):
    """Synchronous format-1 tracks. Start each part's delta clock at tick zero."""
    def title(label):
        return b"\x00\xff\x03" + delta(len(label)) + label

    tracks = [_track(title(b"Tempo") + b"\x00\xff\x51\x03" + tempo(speed).to_bytes(3, "big"))]
    for channel, label in enumerate((b"Melody", b"Harmony" if harmony else b"Canon", b"Chords")):
        part = [note for note in notes if note.channel == channel]
        if part:
            tracks.append(_track(title(label), part))
    header = struct.pack(">4sIHHH", b"MThd", 6, 1, len(tracks), PPQ)
    return header + b"".join(tracks)
