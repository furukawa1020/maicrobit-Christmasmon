"""Non-blocking score preview using Windows MIDI, separate from voice playback."""

from collections import deque
import ctypes
import sys
from time import monotonic

from score import Event, Note, PPQ, events, tempo


def with_click(notes, beats=4):
    """Prepend one bar per practice pass. GM channel ten carries wood blocks."""
    if not notes:
        return []
    lead = beats * PPQ
    result = [n._replace(start=n.start+lead, end=n.end+lead) for n in notes]
    end = max(n.end for n in result)
    for tick in range(0, end, PPQ):
        key = 76 if tick % lead == 0 else 77
        result.append(Note(tick, min(end, tick+50), key, -1, channel=9))
    return result


class MidiPort:
    """Open the default MIDI output only on an explicit preview request."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows MIDI unavailable")
        self.api = ctypes.WinDLL("winmm")
        self.handle = ctypes.c_void_p()
        if self.api.midiOutOpen(ctypes.byref(self.handle), -1, 0, 0, 0):
            raise OSError("midiOutOpen")

    def send(self, message):
        if self.api.midiOutShortMsg(self.handle, int.from_bytes(message, "little")):
            raise OSError("midiOutShortMsg")

    def close(self):
        self.api.midiOutReset(self.handle)
        self.api.midiOutClose(self.handle)


class Preview:
    def __init__(self, root, changed, failed):
        self.root = root
        self.changed = changed
        self.failed = failed
        self.port = self.timer = None
        self.paused = False
        self.sounding = set()

    @property
    def active(self):
        return {source for channel, _, source in self.sounding if channel != 9}

    @property
    def playing(self):
        return self.port is not None

    def play(self, notes, speed=100, *, loop=False, click=False, beats=4):
        self.stop()
        try:
            self.port = MidiPort()
        except OSError:
            self.failed()
            return
        self.ms_per_tick = tempo(speed) / (PPQ * 1000)
        self.sequence = events(with_click(notes, beats) if click else notes)
        self.pending = deque(self.sequence)
        self.offset = 0
        self.period = self.sequence[-1].tick if loop and self.sequence else 0
        self.start = monotonic()
        self.advance()

    def toggle_pause(self):
        if not self.playing:
            return
        if self.paused:
            self.paused = False
            self.start = monotonic() - self.saved_elapsed
            # Reconstruct the sustaining voices from their event boundaries.
            # advance() discards all complete notes before the resume point.
            self.pending = deque(self.sequence)
            self.offset = 0
            self.advance()
            return

        self.saved_elapsed = monotonic() - self.start
        self.paused = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        try:
            for channel, key, source in self.sounding:
                self.port.send(Event(0, False, key, source, channel).message())
        except OSError:
            self.stop()
            self.failed()
            return
        self.sounding.clear()
        self.changed()

    def advance(self):
        if self.paused or not self.playing:
            return
        self.timer = None
        elapsed = round((monotonic() - self.start) * 1000)
        due = {}
        while self.pending:
            delay = round((self.offset + self.pending[0].tick) * self.ms_per_tick) - elapsed
            if delay > 0:
                break
            event = self.pending.popleft()
            voice = event.channel, event.key, event.source
            # A late callback may cover both edges of a note. Cancel such pairs
            # before sending anything, preserving the order of the other edges.
            if event.on:
                due[voice, True] = event
            elif due.pop((voice, True), None) is None and voice in self.sounding:
                due[voice, False] = event
            if not self.pending and self.period:
                # Anchor repeats to the original clock. Skip entire missed passes
                # after a long pause instead of firing a burst of stale notes.
                current = int(elapsed / (self.period * self.ms_per_tick))
                self.offset = max(self.offset + self.period, current * self.period)
                self.pending.extend(self.sequence)

        for (voice, on), event in due.items():
            try:
                self.port.send(event.message())
            except OSError:
                self.stop()
                self.failed()
                return
            if on:
                self.sounding.add(voice)
            else:
                self.sounding.discard(voice)
        if self.pending:
            self.timer = self.root.after(delay, self.advance)
            self.changed()
        else:
            self.stop()

    def stop(self):
        if not self.playing:
            return
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.port.close()
        self.port = None
        self.paused = False
        self.pending.clear()
        self.sequence = ()
        self.sounding.clear()
        self.changed()
