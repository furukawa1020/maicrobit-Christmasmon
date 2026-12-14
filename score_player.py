"""Non-blocking score preview using Windows MIDI, separate from voice playback."""

from collections import deque
import ctypes
import sys
from time import monotonic

from score import PPQ, events, tempo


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
        self.sounding = set()

    @property
    def active(self):
        return {source for _, _, source in self.sounding}

    @property
    def playing(self):
        return self.port is not None

    def play(self, notes, speed=100):
        self.stop()
        try:
            self.port = MidiPort()
        except OSError:
            self.failed()
            return
        self.ms_per_tick = tempo(speed) / (PPQ * 1000)
        self.pending = deque(events(notes))
        self.start = monotonic()
        self.advance()

    def advance(self):
        self.timer = None
        elapsed = round((monotonic() - self.start) * 1000)
        while self.pending:
            delay = round(self.pending[0].tick * self.ms_per_tick) - elapsed
            if delay > 0:
                self.timer = self.root.after(delay, self.advance)
                self.changed()
                return
            event = self.pending.popleft()
            try:
                self.port.send(event.message())
            except OSError:
                self.stop()
                self.failed()
                return
            voice = event.channel, event.key, event.source
            if event.on:
                self.sounding.add(voice)
            else:
                self.sounding.discard(voice)
        self.stop()

    def stop(self):
        if not self.playing:
            return
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.port.close()
        self.port = None
        self.sounding.clear()
        self.changed()
