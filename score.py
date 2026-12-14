"""Convert the board's score to standard MIDI without retaining microphone audio."""

import struct
from typing import NamedTuple


FPS = 50
PPQ = 500  # At 120 BPM one MIDI tick represents one millisecond.
TEMPO = 500_000  # microseconds per quarter note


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


def arrange(notes, semitones=0, reverse=False, grid=0, canon=False):
    # The board reports MIDI keys 40-84, so ±1 octave stays well inside 0-127.
    score = [n._replace(key=n.key + semitones) for n in notes]
    if grid:
        score = quantize(score, grid)
    if reverse and score:
        # Reflect the sounding phrase, keeping the count-in at the front.
        axis = score[0].start + score[-1].end
        score = [n._replace(start=axis-n.end, end=axis-n.start) for n in reversed(score)]
    if canon:
        delay = 2 * PPQ
        score += [n._replace(start=n.start+delay, end=n.end+delay, channel=1) for n in score]
    return score


class Event(NamedTuple):
    tick: int
    on: bool
    key: int
    source: int
    channel: int

    def message(self):
        status = (0x90 if self.on else 0x80) | self.channel
        velocity = 80 if self.channel == 0 else 64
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


def midi_file(notes, speed=100):
    """Return one format-0 track, including the leading and intermediate rests."""
    track = bytearray(b"\x00\xff\x51\x03" + tempo(speed).to_bytes(3, "big"))
    previous = 0
    for event in events(notes):
        track.extend(delta(event.tick - previous))
        track.extend(event.message())
        previous = event.tick
    track.extend(b"\x00\xff\x2f\x00")
    header = struct.pack(">4sIHHH4sI", b"MThd", 6, 0, 1, PPQ, b"MTrk", len(track))
    return header + track
